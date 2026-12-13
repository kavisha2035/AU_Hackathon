"""Capital Market Exposure summary (a slide: limits and utilisation as a table, exposure amount in a text box).

CONFIDENTIAL input: read locally, never sent to an LLM (the registry marks the document confidential). Only figures the slide
states are returned; limits expressed as a % of net worth stay percentages (net worth is not on the slide, so no INR limit is derived)."""
from __future__ import annotations
import re
from decimal import Decimal
from pathlib import Path

D = Decimal
PCT = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def parse_exposure_slide(path: Path) -> dict:
    """{"rows": [{"item", "regulatory_limit_pct", "internal_limit_pct", "utilisation_pct", "basis"}], "exposure_inr_cr": Decimal|None,
        "as_on": "YYYY-MM-DD"|None, "slide": n}. Missing pieces are simply absent (None); nothing is assumed."""
    from pptx import Presentation
    out = {"rows": [], "exposure_inr_cr": None, "as_on": None, "slide": None}
    for n, slide in enumerate(Presentation(str(path)).slides, 1):
        for sh in slide.shapes:
            if getattr(sh, "has_table", False) and sh.has_table:
                rows = [[" ".join(c.text.split()) for c in r.cells] for r in sh.table.rows]
                head = [h.lower() for h in rows[0]] if rows else []
                col = {k: next((i for i, h in enumerate(head) if k in h), None) for k in ("regulatory", "internal", "utili")}
                for r in rows[1:]:
                    if len(r) < 5 or not r[1].strip():
                        continue
                    pct = lambda i: (D(PCT.search(r[i]).group(1)) if i is not None and PCT.search(r[i]) else None)
                    out["rows"].append({"item": r[1], "regulatory_limit_pct": pct(col["regulatory"]), "internal_limit_pct": pct(col["internal"]),
                                        "utilisation_pct": pct(col["utili"]),
                                        "basis": "net worth" if any("net worth" in c.lower() for c in r[2:5]) else None})
                out["slide"] = n
            elif sh.has_text_frame:
                m = re.search(r"Exposure as on\s+([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})\s*([\d,]+(?:\.\d+)?)\s*Crore", " ".join(sh.text_frame.text.split()), re.I)
                if m:
                    from app.core.verify import parse_date
                    d = parse_date(f"{m.group(1)} {m.group(2)}, {m.group(3)}")
                    out["as_on"], out["exposure_inr_cr"], out["slide"] = (d.isoformat() if d else None), D(m.group(4).replace(",", "")), n
    return out
