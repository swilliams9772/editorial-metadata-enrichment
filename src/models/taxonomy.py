"""Taxonomy and ontology management.

Taxonomies are versioned and loaded from YAML configuration.  The system
supports multiple taxonomy versions simultaneously so that in-flight
proposals are never orphaned when the taxonomy evolves.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class TaxonomyNode(BaseModel):
    id: str
    label: str
    children: list[TaxonomyNode] = Field(default_factory=list)
    parent_id: str | None = None
    subtypes: list[str] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)


class SensitivityDimension(BaseModel):
    id: str
    label: str
    levels: list[str]


class MaturityRating(BaseModel):
    id: str
    label: str
    age_threshold: int


class RelationType(BaseModel):
    id: str
    label: str
    source_type: str
    target_type: str


class TaxonomyVersion(BaseModel):
    version: str
    effective_date: str
    genres: list[TaxonomyNode] = Field(default_factory=list)
    themes: list[TaxonomyNode] = Field(default_factory=list)
    moods: list[TaxonomyNode] = Field(default_factory=list)
    entity_types: list[TaxonomyNode] = Field(default_factory=list)
    relation_types: list[RelationType] = Field(default_factory=list)
    maturity_ratings: list[MaturityRating] = Field(default_factory=list)
    sensitivity_dimensions: list[SensitivityDimension] = Field(default_factory=list)
    loaded_at: datetime = Field(default_factory=datetime.utcnow)

    def all_genre_ids(self) -> set[str]:
        ids: set[str] = set()
        for node in self.genres:
            ids.add(node.id)
            for child in node.children:
                ids.add(child.id)
        return ids

    def all_theme_ids(self) -> set[str]:
        return {t.id for t in self.themes}

    def all_mood_ids(self) -> set[str]:
        return {m.id for m in self.moods}

    def valid_sensitivity_level(self, dimension_id: str, level: str) -> bool:
        for dim in self.sensitivity_dimensions:
            if dim.id == dimension_id:
                return level in dim.levels
        return False

    def genre_label(self, genre_id: str) -> str | None:
        for node in self.genres:
            if node.id == genre_id:
                return node.label
            for child in node.children:
                if child.id == genre_id:
                    return child.label
        return None


class TaxonomyRegistry:
    """Holds multiple taxonomy versions and resolves the active one."""

    def __init__(self) -> None:
        self._versions: dict[str, TaxonomyVersion] = {}
        self._active_version: str | None = None

    @property
    def active(self) -> TaxonomyVersion:
        if self._active_version is None:
            raise RuntimeError("No taxonomy loaded")
        return self._versions[self._active_version]

    def load_from_yaml(self, path: str | Path) -> TaxonomyVersion:
        path = Path(path)
        with path.open() as f:
            raw = yaml.safe_load(f)

        taxonomy = TaxonomyVersion(
            version=raw["version"],
            effective_date=raw["effective_date"],
            genres=[TaxonomyNode(**g) for g in raw.get("genres", [])],
            themes=[TaxonomyNode(**t) for t in raw.get("themes", [])],
            moods=[TaxonomyNode(**m) for m in raw.get("moods", [])],
            entity_types=[TaxonomyNode(**e) for e in raw.get("entity_types", [])],
            relation_types=[RelationType(**r) for r in raw.get("relation_types", [])],
            maturity_ratings=[MaturityRating(**mr) for mr in raw.get("maturity_ratings", [])],
            sensitivity_dimensions=[
                SensitivityDimension(**s) for s in raw.get("sensitivity_dimensions", [])
            ],
        )
        self._versions[taxonomy.version] = taxonomy
        self._active_version = taxonomy.version
        return taxonomy

    def get_version(self, version: str) -> TaxonomyVersion | None:
        return self._versions.get(version)

    @property
    def versions(self) -> list[str]:
        return list(self._versions.keys())


_registry = TaxonomyRegistry()


def get_taxonomy_registry() -> TaxonomyRegistry:
    return _registry
