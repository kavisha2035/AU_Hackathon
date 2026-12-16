"""Import a hand-labelled gold workbook (sheet 'Gold_Labels') into the benchmark's gold.yaml.

    python -m app.benchmark.gold_import Gold.xlsx benchmark/tonbo/gold.yaml

Rules: 'Not disclosed ...' -> expected missing (value null); 'Not applicable ...' -> status not_applicable;
type number -> numeric value; type text -> keep the sentence in a comment and require `contains` phrases that a
human fills in (free text is never auto-matched). Rows whose Expected_System_Result or Gold_Confidence says
PROVISIONAL / Medium are marked provisional (excluded from the score until verified). Pages are NOT imported:
workbooks cite printed page numbers, the system cites PDF pages, so add `page:` by hand after checking."""
from __future__ import annotations
import sys
from pathlib import Path
import yaml
from openpyxl import load_workbook


def convert(xlsx: Path) -> dict:
    ws = load_workbook(xlsx, data_only=True)["Gold_Labels"]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(h) for h in rows[0]]
    out: dict[str, dict] = {}
    for r in rows[1:]:
        d = dict(zip(hdr, r))
        name = d.get("Field_Name")
        if not name:
            continue
        gv = d.get("Gold_Value"); text = str(gv).strip() if gv is not None else ""
        e: dict = {}
        if text.lower().startswith("not disclosed"):
            e["value"] = None
        elif text.lower().startswith("not applicable"):
            e["status"] = "not_applicable"
        elif str(d.get("Type", "")).lower() == "text":
            e["value"] = text; e["contains"] = None            # human: list the phrases that must appear
        else:
            e["value"] = float(text) if "." in text else int(float(text))
        if "provisional" in str(d.get("Expected_System_Result", "")).lower() or str(d.get("Gold_Confidence", "")).lower() == "medium":
            e["provisional"] = True
        e["source_note"] = str(d.get("Source_Page_or_Location") or "")
        out[str(name)] = e
    return {"fields": out}


def main(argv=None) -> int:
    a = argv if argv is not None else sys.argv[1:]
    if len(a) != 2:
        print(__doc__); return 2
    data = convert(Path(a[0]))
    Path(a[1]).parent.mkdir(parents=True, exist_ok=True)
    Path(a[1]).write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"wrote {len(data['fields'])} labels to {a[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
