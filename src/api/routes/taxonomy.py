"""Taxonomy API — view and manage taxonomy versions."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from src.models.taxonomy import get_taxonomy_registry

router = APIRouter(prefix="/api/taxonomy", tags=["taxonomy"])


@router.get("/")
async def list_versions() -> dict:
    registry = get_taxonomy_registry()
    return {
        "active_version": registry.active.version if registry._active_version else None,
        "versions": registry.versions,
    }


@router.get("/active")
async def get_active_taxonomy() -> dict:
    registry = get_taxonomy_registry()
    try:
        tax = registry.active
    except RuntimeError:
        raise HTTPException(status_code=503, detail="No taxonomy loaded")

    return {
        "version": tax.version,
        "effective_date": tax.effective_date,
        "genres": [{"id": g.id, "label": g.label, "children": [{"id": c.id, "label": c.label} for c in g.children]} for g in tax.genres],
        "themes": [{"id": t.id, "label": t.label} for t in tax.themes],
        "moods": [{"id": m.id, "label": m.label} for m in tax.moods],
        "entity_types": [{"id": e.id, "label": e.label, "subtypes": e.subtypes} for e in tax.entity_types],
        "relation_types": [{"id": r.id, "label": r.label} for r in tax.relation_types],
        "maturity_ratings": [{"id": mr.id, "label": mr.label, "age_threshold": mr.age_threshold} for mr in tax.maturity_ratings],
        "sensitivity_dimensions": [{"id": s.id, "label": s.label, "levels": s.levels} for s in tax.sensitivity_dimensions],
    }


@router.get("/genres")
async def list_genres() -> dict:
    registry = get_taxonomy_registry()
    tax = registry.active
    return {
        "genres": [
            {
                "id": g.id,
                "label": g.label,
                "children": [{"id": c.id, "label": c.label} for c in g.children],
            }
            for g in tax.genres
        ]
    }


@router.get("/validate/{field_name}/{value}")
async def validate_taxonomy_value(field_name: str, value: str) -> dict:
    registry = get_taxonomy_registry()
    tax = registry.active

    valid_sets: dict[str, set[str]] = {
        "genre": tax.all_genre_ids(),
        "theme": tax.all_theme_ids(),
        "mood": tax.all_mood_ids(),
        "maturity_rating": {mr.id for mr in tax.maturity_ratings},
    }

    valid = valid_sets.get(field_name)
    if valid is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown field: {field_name}. Valid: {list(valid_sets.keys())}",
        )

    return {"field": field_name, "value": value, "valid": value in valid}
