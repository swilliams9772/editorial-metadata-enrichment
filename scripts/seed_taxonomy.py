#!/usr/bin/env python3
"""Load and verify the taxonomy from YAML config."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import get_settings
from src.models.taxonomy import get_taxonomy_registry


def main():
    settings = get_settings()
    registry = get_taxonomy_registry()
    taxonomy = registry.load_from_yaml(settings.taxonomy_path)

    print(f"Taxonomy version: {taxonomy.version}")
    print(f"Effective date:   {taxonomy.effective_date}")
    print(f"Genres:           {len(taxonomy.genres)} top-level, {len(taxonomy.all_genre_ids())} total")
    print(f"Themes:           {len(taxonomy.themes)}")
    print(f"Moods:            {len(taxonomy.moods)}")
    print(f"Entity types:     {len(taxonomy.entity_types)}")
    print(f"Relation types:   {len(taxonomy.relation_types)}")
    print(f"Maturity ratings: {len(taxonomy.maturity_ratings)}")
    print(f"Sensitivity dims: {len(taxonomy.sensitivity_dimensions)}")
    print()

    for genre in taxonomy.genres:
        children = ", ".join(c.label for c in genre.children)
        print(f"  {genre.label}: {children or '(no subgenres)'}")


if __name__ == "__main__":
    main()
