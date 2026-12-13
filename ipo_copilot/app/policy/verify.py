"""Policy document verification and version tracking.

The rules in config/policy/rules.yaml are only allowed to drive an automated conclusion once a human has encoded them
from the bank's real policy AND each rule can be traced to the policy text. This module checks that traceability and
records which document the rules came from. It never writes a clause number, quote or threshold itself: those are typed
in by a person from the actual policy; this tool only confirms them against the document and fingerprints it.

A rule is VERIFIED only if all of these hold:
  * `clause` is a real reference (not blank / "TBD");
  * `quote` (verbatim policy wording supplied by the person encoding the rule) occurs in the policy text;
  * the `clause` label occurs in the policy text shortly before (or inside) that quote;
  * the numbers in `threshold` all occur in the quote (non-numeric thresholds must occur in the quote as text).
Anything else is reported with the specific reason and left unverified.

CLI:  python -m app.policy.verify --policy <policy.pdf|.docx|.txt> [--rules config/policy/rules.yaml]
        [--version "<policy version>"] [--effective-date YYYY-MM-DD] [--write OUT.yaml]
Without --write it only prints the report (exit 1 if any rule is not verified)."""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path
import yaml
from app.ingest.registry import sha256_file

UNRESOLVED = {"", "tbd", "n/a", "na", "none", "todo", "-"}
NEAR_CHARS = 800        # the clause label must appear within this many characters before the quote


def is_unresolved(clause) -> bool:
    return str(clause or "").strip().lower() in UNRESOLVED


def load_policy_text(path: Path) -> str:
    """Plain text of the policy document (PDF, DOCX or text). Raises on an unreadable/empty file."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        # text layer where present, local OCR for scanned pages (raises OCRError if a page is unreadable;
        # a rule can only be verified against text we actually read, so failure here is never silent)
        from app.ingest.parse import parse_pdf
        text = "\n".join(p.text for p in parse_pdf(path))
    elif ext == ".docx":
        from docx import Document
        doc = Document(str(path))
        text = "\n".join(p.text for p in doc.paragraphs)
        for t in doc.tables:
            for row in t.rows:
                text += "\n" + " | ".join(c.text for c in row.cells)
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        raise ValueError(f"no extractable text in {path.name}")
    return text


def _norm(s: str) -> str:
    s = (s or "").replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-").replace("−", "-").replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip().casefold()


def _squash(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", (s or "").casefold())


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(s: str) -> set[str]:
    return {m.group(0).replace(",", "").rstrip("0").rstrip(".") if "." in m.group(0) else m.group(0).replace(",", "")
            for m in _NUM.finditer(s)}


def check_rule(rule: dict, text_norm: str) -> dict:
    rid, clause = rule.get("rule_id"), rule.get("clause")
    if is_unresolved(clause):
        return {"rule_id": rid, "ok": False, "reason": "clause reference not yet supplied (TBD)"}
    quote = _norm(rule.get("quote") or "")
    if not quote:
        return {"rule_id": rid, "ok": False, "reason": "no verbatim `quote` from the policy to check the clause against"}
    at = text_norm.find(quote)
    exact = at >= 0
    if not exact:
        # OCR of a scanned policy drops spaces and swaps quote marks: compare on letters and digits only (the same words
        # in the same order), which is still a verbatim check of the wording, just blind to spacing and punctuation
        sq, qq = _squash(text_norm), _squash(quote)
        at = sq.find(qq) if qq else -1
        if at < 0:
            return {"rule_id": rid, "ok": False, "reason": "quote not found in the policy text"}
        window = sq[max(0, at - NEAR_CHARS): at + len(qq)]
        if _squash(str(clause)) not in window:
            return {"rule_id": rid, "ok": False, "reason": f"clause label {clause!r} not found within {NEAR_CHARS} characters before the quote"}
    lo = max(0, at - NEAR_CHARS)
    window = text_norm[lo: at + len(quote)] if exact else window
    if exact and _norm(str(clause)) not in window:
        return {"rule_id": rid, "ok": False, "reason": f"clause label {clause!r} not found within {NEAR_CHARS} characters before the quote"}
    thr = rule.get("threshold")
    if thr is not None and str(thr).strip():
        tn = _norm(str(thr))
        want = _numbers(tn)
        if want:
            if not want <= _numbers(quote):
                return {"rule_id": rid, "ok": False, "reason": f"threshold {thr!r} not found in the quoted wording"}
        elif tn not in quote:
            return {"rule_id": rid, "ok": False, "reason": f"threshold {thr!r} not found in the quoted wording"}
    return {"rule_id": rid, "ok": True, "reason": "clause, quote and threshold found in the policy text"}


def verify_rules(cfg: dict, policy_path: Path) -> dict:
    text = _norm(load_policy_text(policy_path))
    results = [check_rule(r, text) for r in cfg["rules"]]
    return {"policy_file": Path(policy_path).name, "policy_checksum": sha256_file(Path(policy_path)),
            "verified": sum(r["ok"] for r in results), "total": len(results), "rules": results}


def apply_report(cfg: dict, report: dict, version: str | None = None, effective_date: str | None = None) -> dict:
    """New config: each rule's `verified` set from the report (a rule that no longer verifies is un-verified), the
    document's checksum/name recorded. Clause, quote and threshold are never touched. If any rule fails to verify the
    checksum is still recorded but the engine's lock (all rules verified) keeps blocking automated conclusions."""
    out = yaml.safe_load(yaml.safe_dump(cfg))
    ok = {r["rule_id"]: r["ok"] for r in report["rules"]}
    for r in out["rules"]:
        r["verified"] = bool(ok.get(r["rule_id"]))
    out["policy_checksum"] = report["policy_checksum"]
    out["policy_document"] = report["policy_file"]
    if version:
        out["policy_version"] = version
    if effective_date:
        out["effective_date"] = effective_date
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--policy", required=True, type=Path)
    ap.add_argument("--rules", default="config/policy/rules.yaml", type=Path)
    ap.add_argument("--version"); ap.add_argument("--effective-date")
    ap.add_argument("--write", type=Path, help="write the updated rules file here (comments are not preserved)")
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(a.rules.read_text(encoding="utf-8"))
    rep = verify_rules(cfg, a.policy)
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    if a.write:
        a.write.write_text(yaml.safe_dump(apply_report(cfg, rep, a.version, a.effective_date), sort_keys=False, allow_unicode=True), encoding="utf-8")
        print(f"wrote {a.write}", file=sys.stderr)
    return 0 if rep["verified"] == rep["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
