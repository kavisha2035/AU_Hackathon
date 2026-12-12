"""Background extraction jobs with real, countable progress and cooperative cancellation.

Stages and their share of the overall bar (weights are fixed constants, the counts inside each stage are real):
  pages    reading the text of every RHP page          30%
  tables   reading tables on the pages the fields need 20%
  sections locating sections                            (instant, no weight)
  fields   extracting each catalogue field             40%
  other documents  reading the other registered offer documents (Prospectus, ads, notices)  10%
A cancelled or failed run changes nothing on the case (Case.extract assigns its result only at the end)."""
from __future__ import annotations
import threading, time
from dataclasses import dataclass, field

STAGES = [("pages", "Reading PDF pages", 0.30), ("tables", "Reading tables", 0.20), ("sections", "Locating sections", 0.0),
          ("fields", "Extracting fields", 0.40), ("other documents", "Reading other offer documents", 0.10)]
LABEL = {k: lab for k, lab, _ in STAGES}


class ExtractionCancelled(Exception):
    pass


@dataclass
class Job:
    state: str = "running"                    # running | succeeded | failed | cancelled
    stage: str = "pages"; done: int = 0; total: int = 0
    started: float = field(default_factory=time.monotonic); finished: float | None = None
    error: str | None = None; fields: int | None = None; llm_extraction: bool = False
    cancel: threading.Event = field(default_factory=threading.Event)
    stage_done: dict = field(default_factory=dict)

    def progress(self, stage: str, done: int, total: int) -> None:
        if self.cancel.is_set():
            raise ExtractionCancelled()
        self.stage, self.done, self.total = stage, done, total
        self.stage_done[stage] = (done, total)

    def percent(self) -> int:
        if self.state == "succeeded":
            return 100
        acc = 0.0
        for k, _, w in STAGES:
            d, t = self.stage_done.get(k, (0, 0))
            acc += w * (d / t if t else 0)
        return min(99, int(acc * 100)) if self.state == "running" else int(acc * 100)

    def view(self) -> dict:
        end = self.finished or time.monotonic()
        return {"state": self.state, "stage": self.stage, "stage_label": LABEL.get(self.stage, self.stage),
                "done": self.done, "total": self.total, "percent": self.percent(), "elapsed_s": round(end - self.started, 1),
                "error": self.error, "fields": self.fields, "llm_extraction": self.llm_extraction}
