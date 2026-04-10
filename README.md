# Editorial Metadata Enrichment

Pipeline for structured editorial metadata enrichment with human review and policy guardrails. Enriches sparse catalog metadata into a rich content graph used by merchandising, search, recommendation, policy, and localization teams.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        API Layer (FastAPI)                       │
├──────────┬──────────┬───────────┬──────────────┬───────────────┤
│ Pipeline │  Review  │ Taxonomy  │  Evaluation  │   Dashboard   │
│   API    │   API    │   API     │    API       │   (Jinja2)    │
├──────────┴──────────┴───────────┴──────────────┴───────────────┤
│                     Pipeline Orchestrator                        │
├────────────┬────────────┬────────────┬────────────┬────────────┤
│  Entity    │  Relation  │   Theme    │  Maturity  │ Confidence │
│ Extraction │ Extraction │ Classific. │ Screening  │ Estimation │
├────────────┴────────────┴────────────┴────────────┴────────────┤
│              Constrained Decoding (Taxonomy Gate)               │
├─────────────────────────┬───────────────────────────────────────┤
│    LLM / VLM Provider   │      Knowledge Graph                  │
│   (OpenAI / Mock)       │   (Entity Resolution)                 │
├─────────────────────────┴───────────────────────────────────────┤
│                        Policy Engine                             │
│        ┌─────────────┬──────────────┬────────────────┐          │
│        │  Sensitivity │   Maturity   │   Regional     │          │
│        │   Rules      │ Consistency  │   Rules        │          │
│        └─────────────┴──────────────┴────────────────┘          │
├─────────────────────────────────────────────────────────────────┤
│                    Review System                                 │
│      ┌─────────┬────────────┬───────────────┬───────────┐      │
│      │  Queue  │  Routing   │   Decision    │   Audit   │      │
│      │ Manager │  Engine    │   Logger      │   Trail   │      │
│      └─────────┴────────────┴───────────────┴───────────┘      │
├─────────────────────────────────────────────────────────────────┤
│                  Persistence (SQLAlchemy + SQLite)               │
└─────────────────────────────────────────────────────────────────┘
```

## Quick Start

```bash
# Clone and install
cd editorial-metadata-enrichment
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Copy and configure environment
cp .env.example .env
# Edit .env with your OpenAI API key (optional — mock LLM works without it)

# Verify taxonomy
python scripts/seed_taxonomy.py

# Run the pipeline on a sample title
python scripts/run_pipeline.py

# Start the server
uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

# Run tests
pytest -v
```

Open http://localhost:8000 for the review dashboard, or http://localhost:8000/docs for the API explorer.

## Pipeline Stages

| Stage | Purpose |
|-------|---------|
| **Entity Extraction** | Identifies people, characters, franchises, locations from synopsis/metadata |
| **Relation Extraction** | Discovers sequel/prequel/spinoff/adaptation relationships between entities |
| **Theme Classification** | Proposes genre, subgenre, theme, mood labels constrained to the taxonomy |
| **Maturity Screening** | Rates content maturity and per-dimension sensitivity (violence, language, etc.) |
| **Constrained Decoding** | Validates all proposed values against the active taxonomy, rejects hallucinations |
| **Confidence Estimation** | Computes overall confidence and decides whether human review is needed |

Every stage produces evidence spans pointing to source material and confidence scores.

## Review Workflow

```
Pipeline → Proposal → Policy Engine → Review Router → Queue
                                                         │
                                          ┌──────────────┤
                                          ▼              ▼
                                      Auto-Approve   Human Review
                                          │              │
                                          ▼              ▼
                                     Apply to Title   Decision
                                                     (approve/edit/reject/escalate)
                                                         │
                                                         ▼
                                                    Audit Trail
```

Proposals are routed to queues based on:
- **Policy queue**: blocking or critical policy flags
- **Sensitivity queue**: high sensitivity ratings
- **General queue**: low confidence or review-flagged fields
- **Auto-approve**: high confidence, no flags

## Policy Guardrails

- **Missing sensitivity rule**: required dimensions must be present
- **Maturity consistency**: rating must match sensitivity levels
- **Minimum metadata**: genres and maturity rating are required
- **Regional rules**: per-country requirements (DE/AT stricter maturity, UK/KR disclosure)

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/pipeline/enrich` | Trigger enrichment for a title |
| GET | `/api/pipeline/status/{title_id}` | Check enrichment status |
| GET | `/api/review/queue` | List review queue items |
| GET | `/api/review/proposal/{id}` | Get proposal details |
| POST | `/api/review/proposal/{id}/decide` | Submit reviewer decision |
| GET | `/api/review/audit/{title_id}` | Get audit trail for a title |
| GET | `/api/taxonomy/active` | Get active taxonomy |
| GET | `/api/taxonomy/validate/{field}/{value}` | Validate a taxonomy value |
| GET | `/api/evaluation/metrics` | Get pipeline metrics |
| GET | `/api/evaluation/dashboard` | Get dashboard data |

## Evaluation Metrics

| Metric | Description |
|--------|-------------|
| Metadata completeness uplift | % increase in filled fields after enrichment |
| Editor acceptance rate | % of proposals approved without changes |
| Correction rate | % of proposals requiring edits |
| Time saved per title | Average review time in seconds |
| Sensitive field precision | Accuracy of maturity/sensitivity predictions |
| Taxonomy consistency | % of proposals with valid taxonomy values |
| Policy escalation rate | % of proposals escalated by reviewers |

## Configuration

Configuration via environment variables (see `.env.example`):

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENAI_API_KEY` | — | OpenAI API key (uses mock if absent) |
| `OPENAI_MODEL` | gpt-4o | Model for candidate generation |
| `CONFIDENCE_REVIEW_THRESHOLD` | 0.8 | Below this, proposals go to review |
| `POLICY_ESCALATION_THRESHOLD` | 0.7 | Escalation sensitivity threshold |
| `REVIEW_SLA_HOURS` | 24 | Base SLA for review completion |
| `DATABASE_URL` | sqlite:///data/editorial.db | Database connection string |

## Taxonomy

Taxonomies are versioned YAML files (`config/taxonomy_v1.yaml`) containing:
- Hierarchical genre tree with subgenres
- Theme, mood, and entity type vocabularies
- Relation types (sequel, spinoff, adaptation, etc.)
- Maturity ratings with age thresholds
- Sensitivity dimensions with ordered levels

The constrained decoding stage ensures every LLM output maps to a valid taxonomy node.

## Project Structure

```
├── config/                  # Settings and taxonomy definitions
│   ├── settings.py
│   └── taxonomy_v1.yaml
├── src/
│   ├── main.py              # FastAPI application
│   ├── models/              # Domain models, DB schema, taxonomy
│   ├── pipeline/            # Enrichment pipeline stages
│   ├── llm/                 # LLM provider abstraction
│   ├── knowledge_graph/     # Entity resolution graph
│   ├── policy/              # Policy engine and regional rules
│   ├── review/              # Review queue and decision logging
│   ├── evaluation/          # Metrics collection
│   ├── audit/               # Immutable audit trail
│   └── api/                 # FastAPI routes and dependencies
├── dashboard/               # Review UI (Jinja2 + vanilla JS)
├── tests/                   # pytest test suite
└── scripts/                 # CLI utilities
```
