"""Date/time-stamped public snapshots (NSE/BSE etc.). Always carry retrieval time."""
from __future__ import annotations
from datetime import datetime, timezone
from app.core.models import Document
from app.ingest.registry import Registry


def display_label(reg: Registry, doc: Document, now: datetime | None = None) -> str:
    stale = reg.stale(doc.doc_id, now)
    return f"{doc.file_name} (retrieved {doc.retrieved_at:%Y-%m-%d %H:%M %Z}){' STALE' if stale else ''}"
