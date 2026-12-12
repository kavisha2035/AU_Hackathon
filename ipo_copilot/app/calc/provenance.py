"""Source-status propagation for calculated metrics.

Every calculation input is traced to the extracted field it came from. A result is
  * not_calculated  if any input it needs is missing (the engine already returns no number; this says which input),
  * unverified      if it IS calculated but any input (direct or through another calculation) is unverified,
  * verified        only if every input is verified.
Status never changes a number: it is metadata computed after the calculation.

DEPS describes what each node needs. A node may need another calculated node (chain), e.g.
  pat -> eps -> pe, and price,shares -> post_issue_mcap -> ev -> ev_to_ebitda."""
from __future__ import annotations
from dataclasses import dataclass
from app.core.models import CalculatedMetric, ExtractedField, ValidationStatus as V

# input key (as in Case.fin_inputs) -> extracted field it is read from
INPUT_SOURCES = {"pat": "restated_pat_fy26", "prev_pat": "restated_pat_fy25", "shares": "post_issue_shares",
                 "price": "price_band_upper"}

DEPS: dict[str, list[str]] = {
    "ebitda_margin": ["ebitda", "revenue"], "pat_margin": ["pat", "revenue"],
    "revenue_growth": ["revenue", "prev_revenue"], "pat_growth": ["pat", "prev_pat"],
    "debt_to_equity": ["total_debt", "net_worth"], "roe": ["pat", "net_worth"], "roce": ["ebit", "capital_employed"],
    "eps": ["pat", "shares"],
    "post_issue_mcap": ["price", "shares"],
    "pe": ["post_issue_mcap", "eps"],               # P/E = price / EPS = mcap / pat (same inputs, so same trust)
    "price_to_book": ["post_issue_mcap", "net_worth"],
    "ev": ["post_issue_mcap", "total_debt", "cash"],
    "ev_to_ebitda": ["ev", "ebitda"], "ev_to_sales": ["ev", "revenue"],
}


@dataclass
class InputTrust:
    key: str
    status: str                  # verified | unverified | missing
    source: str | None           # extracted field name
    reason: str = ""


def field_trust(f: ExtractedField | None, accepted: set[str] | None = None) -> tuple[str, str]:
    """(verified|unverified|missing, reason). Verified, not-applicable, reviewer-corrected (with a supported citation) or
    reviewer-accepted values are trusted; low-confidence and unsupported corrections are not."""
    if f is None:
        return "missing", "field not extracted"
    if f.value is None:
        return "missing", f"{f.status.value.replace('_', ' ')}" + (f": {f.excerpt}" if f.excerpt else "")
    if f.name in (accepted or set()):
        return "verified", "accepted by reviewer"
    if f.status == V.VERIFIED or f.status == V.NOT_APPLICABLE:
        return "verified", ""
    if f.status == V.CORRECTED:
        if f.confidence is not None and f.confidence < 0.5 and not f.citation_ack:
            return "unverified", "reviewer correction without a verified source citation"
        return "verified", "reviewer-corrected"
    if f.status == V.LOW_CONFIDENCE:
        note = f.unit_note if f.unit_note and "confirm the unit" in f.unit_note else ""
        return "unverified", "low confidence" + (f" ({note})" if note else "")
    return "unverified", f.status.value.replace("_", " ")


def input_trust(fields: list[ExtractedField], accepted: set[str] | None = None,
                sources: dict[str, str] | None = None) -> dict[str, InputTrust]:
    F = {f.name: f for f in fields}
    out = {}
    for k, name in (sources or INPUT_SOURCES).items():
        st, why = field_trust(F.get(name), accepted)
        out[k] = InputTrust(k, st, name, why)
    return out


def _walk(node: str, trust: dict[str, InputTrust], path: tuple[str, ...] = ()):
    """Yield (root input trust, path of calculated nodes above it)."""
    if node in DEPS:
        for d in DEPS[node]:
            yield from _walk(d, trust, path + (node,))
    else:
        yield trust.get(node) or InputTrust(node, "missing", None, "no extracted field is mapped to this input"), path


def node_status(node: str, trust: dict[str, InputTrust], computed: bool = True) -> dict:
    """{'status','reason','unverified_inputs'} for a calculation node, from its root inputs."""
    seen, missing, unver = set(), [], []
    for t, path in _walk(node, trust):
        if (t.key, t.status) in seen:
            continue
        seen.add((t.key, t.status))
        src = f" <- {t.source}" if t.source else ""
        via = " via " + " > ".join(path[1:]) if len(path) > 1 else ""      # calculated nodes between the metric and the input
        if t.status == "missing":
            missing.append(f"{t.key}{src} ({t.reason})")
        elif t.status == "unverified":
            unver.append(f"{t.key}{src} ({t.reason}){via}")
    if missing or not computed:
        why = ("input missing: " + "; ".join(missing)) if missing else "not calculated"
        return {"status": "not_calculated", "reason": why, "unverified_inputs": unver}
    if unver:
        return {"status": "unverified", "reason": "UNVERIFIED because " + "; ".join(unver), "unverified_inputs": unver}
    return {"status": "verified", "reason": "", "unverified_inputs": []}


def annotate(metrics: list[CalculatedMetric], trust: dict[str, InputTrust]) -> dict[str, dict]:
    """Set status / status_reason / unverified_inputs on each metric (numbers untouched). Returns the status of every
    node, including intermediate ones that are not reported metrics (post_issue_mcap, ev)."""
    out = {}
    for m in metrics:
        st = node_status(m.metric, trust, computed=m.result is not None)
        if m.result is None and st["status"] == "not_calculated" and m.exception and not st["reason"].startswith("input missing"):
            st["reason"] = m.exception
        m.status, m.status_reason, m.unverified_inputs = st["status"], st["reason"] or None, st["unverified_inputs"]
        out[m.metric] = st
    for n in DEPS:
        out.setdefault(n, node_status(n, trust))
    return out
