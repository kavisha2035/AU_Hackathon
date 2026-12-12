"""Document registry: ID, name, type, version, owner, confidentiality, checksum, timestamp."""
from __future__ import annotations
import hashlib, json, shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from app.core.models import Confidentiality, Document

DOC_TYPES = {"rhp", "anchor_letter", "policy_extract", "exposure_summary", "market_snapshot",
             "price_band_ad", "rating_rationale", "template", "previous_note",
             "prospectus", "basis_for_offer_price", "basis_of_allotment", "post_offer_report"}
SNAPSHOT_TYPES = {"market_snapshot"}
# Internal/confidential types may never be sent to the LLM.
DEFAULT_CONF = {"policy_extract": Confidentiality.CONFIDENTIAL, "exposure_summary": Confidentiality.CONFIDENTIAL}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


class Registry:
    def __init__(self, root: Path):
        self.root = Path(root); (self.root / "files").mkdir(parents=True, exist_ok=True)
        self.index = self.root / "registry.json"
        self.docs: dict[str, Document] = {}
        if self.index.exists():
            for d in json.loads(self.index.read_text(encoding="utf-8")):
                doc = Document.model_validate(d); self.docs[doc.doc_id] = doc

    def register(self, path: str | Path, doc_type: str, source_owner: str,
                 confidentiality: Confidentiality | None = None, version: str | None = None,
                 retrieved_at: datetime | None = None) -> Document:
        path = Path(path)
        if doc_type not in DOC_TYPES:
            raise ValueError(f"unknown doc_type {doc_type}")
        if doc_type in SNAPSHOT_TYPES and retrieved_at is None:
            raise ValueError("market snapshots require retrieved_at")
        checksum = sha256_file(path)
        for d in self.docs.values():  # idempotent on identical content + type
            if d.checksum == checksum and d.doc_type == doc_type:
                return d
        doc_id = f"{doc_type}-{len([d for d in self.docs.values() if d.doc_type == doc_type]) + 1:03d}"
        shutil.copy2(path, self.root / "files" / f"{doc_id}{path.suffix}")  # immutable copy
        doc = Document(doc_id=doc_id, file_name=path.name, doc_type=doc_type, version=version,
                       source_owner=source_owner,
                       confidentiality=confidentiality or DEFAULT_CONF.get(doc_type, Confidentiality.PUBLIC),
                       checksum=checksum, ingested_at=datetime.now(timezone.utc), retrieved_at=retrieved_at)
        self.docs[doc_id] = doc
        self.index.write_text(json.dumps([d.model_dump(mode="json") for d in self.docs.values()], indent=2),
                              encoding="utf-8")
        return doc

    def path_of(self, doc_id: str) -> Path:
        return next((self.root / "files").glob(f"{doc_id}.*"))

    def llm_allowed(self, doc_id: str) -> bool:
        return self.docs[doc_id].confidentiality == Confidentiality.PUBLIC

    def stale(self, doc_id: str, now: datetime | None = None, max_age_h: float = 24) -> bool:
        d = self.docs[doc_id]
        if d.retrieved_at is None:
            return False
        return (now or datetime.now(timezone.utc)) - d.retrieved_at > timedelta(hours=max_age_h)
