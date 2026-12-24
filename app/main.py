"""App factory: registers every router from AGENTS.md §2, static files and the health check."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import auth, items, jira, jobs, meetings, pages, shares, transcript, users
from app.api.upload_guard import UploadGuard
from app.db.session import dispose_engine

STATIC_DIR = Path(__file__).resolve().parent / "static"

# The API takes small JSON bodies; only the upload route sets a higher limit of its own.
MAX_JSON_BODY_BYTES = 1024 * 1024

# Mounted under /api. Each module only fills its own `router`.
API_ROUTER_MODULES = {
    "auth": auth,
    "users": users,
    "shares": shares,
    "meetings": meetings,
    "jobs": jobs,
    "transcript": transcript,
    "items": items,
    "jira": jira,
}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    app = FastAPI(title="Epilogos API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(UploadGuard)

    @app.get("/health", tags=["system"])
    async def health_check() -> dict[str, str]:
        return {"status": "ok"}

    for module in API_ROUTER_MODULES.values():
        app.include_router(module.router, prefix="/api", max_body_size=MAX_JSON_BODY_BYTES)
    app.include_router(pages.router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
