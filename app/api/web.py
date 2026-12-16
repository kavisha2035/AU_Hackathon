"""Single-process deployment entry: the API under /api and the built React UI at /.
Run: uvicorn app.api.web:app --host 0.0.0.0 --port 8000 --workers 1   (one worker: sessions are in memory)"""
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.api import main

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

app = FastAPI(title="IPO Copilot (web)", lifespan=main.lifespan)
app.mount("/api", main.app)
if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="ui")
