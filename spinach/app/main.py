from __future__ import annotations
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.storage.db import init_db

app = FastAPI(title="Spinach – LLM Dataset Evaluator")

_STATIC = Path(__file__).parent / "static"


@app.on_event("startup")
async def startup() -> None:
    init_db()


app.include_router(router)
app.mount("/static", StaticFiles(directory=_STATIC), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(_STATIC / "index.html")


@app.get("/{full_path:path}")
async def spa_fallback(full_path: str) -> FileResponse:
    # Serve index.html for all non-API routes so the SPA handles routing
    return FileResponse(_STATIC / "index.html")
