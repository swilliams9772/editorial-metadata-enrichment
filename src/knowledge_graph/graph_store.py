"""In-memory knowledge graph for entity and relation consistency.

In production this would be backed by a graph database (Neo4j, Neptune, etc.).
The in-memory implementation demonstrates the interface and provides
consistency checking during pipeline runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import structlog

from src.models.domain import Entity, Relation

logger = structlog.get_logger()


@dataclass
class GraphNode:
    entity_id: str
    entity_type: str
    name: str
    aliases: set[str] = field(default_factory=set)
    external_ids: dict[str, str] = field(default_factory=dict)
    properties: dict = field(default_factory=dict)


@dataclass
class GraphEdge:
    relation_id: str
    relation_type: str
    source_id: str
    target_id: str
    properties: dict = field(default_factory=dict)


class KnowledgeGraph:
    """In-memory entity/relation graph with disambiguation support."""

    def __init__(self) -> None:
        self._nodes: dict[str, GraphNode] = {}
        self._edges: dict[str, GraphEdge] = {}
        self._name_index: dict[str, list[str]] = {}

    @property
    def node_count(self) -> int:
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        return len(self._edges)

    def add_entity(self, entity: Entity) -> str:
        """Add or merge an entity, returning the canonical entity ID."""
        existing = self.resolve_entity(entity.name, entity.entity_type)
        if existing:
            node = self._nodes[existing]
            node.aliases.update(entity.aliases)
            node.external_ids.update(entity.external_ids)
            logger.debug("graph_entity_merged", name=entity.name, canonical_id=existing)
            return existing

        node = GraphNode(
            entity_id=entity.entity_id,
            entity_type=entity.entity_type,
            name=entity.name,
            aliases=set(entity.aliases),
            external_ids=entity.external_ids,
        )
        self._nodes[entity.entity_id] = node

        self._index_name(entity.name, entity.entity_id)
        for alias in entity.aliases:
            self._index_name(alias, entity.entity_id)

        return entity.entity_id

    def add_relation(self, relation: Relation) -> None:
        edge = GraphEdge(
            relation_id=relation.relation_id,
            relation_type=relation.relation_type,
            source_id=relation.source_id,
            target_id=relation.target_id,
            properties=relation.metadata,
        )
        self._edges[relation.relation_id] = edge

    def resolve_entity(
        self, name: str, entity_type: str | None = None
    ) -> str | None:
        """Find an existing entity by name or alias, optionally filtered by type."""
        key = name.lower().strip()
        candidates = self._name_index.get(key, [])

        if entity_type:
            candidates = [
                eid for eid in candidates
                if self._nodes[eid].entity_type.lower() == entity_type.lower()
            ]

        if len(candidates) == 1:
            return candidates[0]
        if len(candidates) > 1:
            logger.warning(
                "graph_ambiguous_entity",
                name=name,
                candidates=len(candidates),
            )
            return candidates[0]
        return None

    def get_entity(self, entity_id: str) -> GraphNode | None:
        return self._nodes.get(entity_id)

    def get_relations_for(self, entity_id: str) -> list[GraphEdge]:
        return [
            e for e in self._edges.values()
            if e.source_id == entity_id or e.target_id == entity_id
        ]

    def find_franchise_titles(self, franchise_id: str) -> list[str]:
        """Find all title IDs connected to a franchise entity."""
        return [
            e.source_id
            for e in self._edges.values()
            if e.target_id == franchise_id and e.relation_type == "Part of Franchise"
        ]

    def _index_name(self, name: str, entity_id: str) -> None:
        key = name.lower().strip()
        if key not in self._name_index:
            self._name_index[key] = []
        if entity_id not in self._name_index[key]:
            self._name_index[key].append(entity_id)


_graph = KnowledgeGraph()


def get_knowledge_graph() -> KnowledgeGraph:
    return _graph
