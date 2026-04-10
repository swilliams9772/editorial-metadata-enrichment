"""FastAPI application entrypoint.

Mounts the API routes, serves the review dashboard, initializes the database
and taxonomy on startup.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from config.settings import get_settings
from src.api.routes import evaluation, pipeline, review, taxonomy
from src.models.database import init_db
from src.models.taxonomy import get_taxonomy_registry

DASHBOARD_DIR = Path(__file__).resolve().parent.parent / "dashboard"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    await init_db()
    registry = get_taxonomy_registry()
    registry.load_from_yaml(settings.taxonomy_path)
    yield


app = FastAPI(
    title="Editorial Metadata Enrichment",
    description=(
        "Pipeline for structured editorial metadata enrichment with "
        "human review and policy guardrails"
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(pipeline.router)
app.include_router(review.router)
app.include_router(taxonomy.router)
app.include_router(evaluation.router)

app.mount("/static", StaticFiles(directory=str(DASHBOARD_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(DASHBOARD_DIR / "templates"))


@app.get("/", response_class=HTMLResponse)
async def dashboard_home(request: Request):
    return templates.TemplateResponse(request=request, name="review_queue.html")


@app.get("/review/{proposal_id}", response_class=HTMLResponse)
async def review_detail(request: Request, proposal_id: str):
    return templates.TemplateResponse(
        request=request, name="title_review.html", context={"proposal_id": proposal_id}
    )


@app.get("/metrics", response_class=HTMLResponse)
async def metrics_page(request: Request):
    return templates.TemplateResponse(request=request, name="metrics.html")


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}
