"""Source-status propagation for calculated metrics.

Every calculation input is traced to the extracted field it came from. A result is
  * not_calculated  if any input it needs is missing (the engine already returns no number; this says which input),
  * unverified      if it IS calculated but any input (direct or through another calculation) is unverified,
  * verified        only if every input is verified.
Status never changes a number: it is metadata computed after the calculation.

DEPS describes what each node needs. A node may need another calculated node (chain), e.g.
  pat -> eps -> pe, and price,shares -> post_issue_mcap -> ev -> ev_to_ebitda."""
from __future__ import annotations
from dataclasses import dataclass, field
from app.calc.periods import label_months
from app.core.models import CalculatedMetric, ExtractedField, ValidationStatus as V

# Calculation input -> the extracted field(s) it is read from. An input with several fields is their SUM (a leading "-"
# subtracts that field) and is only available when every part is: a debt figure missing its short-term part would
# silently understate leverage. Definitions follow the RHP's own (Basis of KPIs / "Other Financial Information"):
#   total_debt       = long-term + short-term borrowings (lease liabilities are not borrowings and are left out)
#   ebit             = EBITDA - depreciation and amortisation            (RHP: "EBIT is calculated as EBITDA minus D&A")
#   capital_employed = total equity - intangible assets - capital WIP + long- and short-term borrowings + deferred tax
#                      liability                                          (RHP: definition of ROCE)
#   cash             = cash and bank balances (other bank balances / deposits are left out: the conservative reading)
INPUT_SOURCES: dict[str, list[str]] = {
    "revenue": ["revenue_from_operations_fy26"], "prev_revenue": ["revenue_from_operations_fy25"],
    "ebitda": ["ebitda_fy26"],
    "pat": ["restated_pat_fy26"], "prev_pat": ["restated_pat_fy25"],
    "net_worth": ["net_worth_fy26"], "prev_net_worth": ["net_worth_fy25"],
    "total_debt": ["long_term_borrowings_fy26", "short_term_borrowings_fy26"],
    "cash": ["cash_and_bank_balances_fy26"],
    "ebit": ["ebitda_fy26", "-depreciation_and_amortisation_fy26"],
    "capital_employed": ["total_equity_fy26", "-intangible_assets_fy26", "-capital_work_in_progress_fy26",
                         "long_term_borrowings_fy26", "short_term_borrowings_fy26", "deferred_tax_liabilities_net_fy26"],
    "shares": ["post_issue_shares"], "price": ["price_band_upper"],
    "total_income": ["total_income_fy26"], "ronw_pct": ["return_on_net_worth_pct_fy26"], "price_lo": ["price_band_lower"],
}
# inputs that are flows over a period (their length matters); shares, price and balance-sheet items are point values
FLOW_INPUTS = {"revenue", "prev_revenue", "ebitda", "pat", "prev_pat", "ebit", "total_income", "ronw_pct"}


def _names(v) -> list[str]:
    return [v] if isinstance(v, str) else list(v)


def _sign(n: str) -> tuple[int, str]:
    return (-1, n[1:]) if n.startswith("-") else (1, n)

DEPS: dict[str, list[str]] = {
    "ebitda_margin": ["ebitda", "revenue"], "pat_margin": ["pat", "total_income"],
    "revenue_growth": ["revenue", "prev_revenue"], "pat_growth": ["pat", "prev_pat"],
    "debt_to_equity": ["total_debt", "net_worth"], "roe": ["pat", "net_worth", "prev_net_worth"], "roce": ["ebit", "capital_employed"],
    "eps": ["pat", "shares"],
    "post_issue_mcap": ["price", "shares"],
    "pe": ["post_issue_mcap", "eps"],               # P/E = price / EPS = mcap / pat (same inputs, so same trust)
    "price_to_book": ["post_issue_mcap", "net_worth"],
    "ev": ["post_issue_mcap", "total_debt", "cash"],
    "ev_to_ebitda": ["ev", "ebitda"], "ev_to_sales": ["ev", "revenue"],
    "mcap_to_sales": ["post_issue_mcap", "revenue"], "pe_lower_band": ["price_lo", "shares", "pat"],
}


@dataclass
class InputTrust:
    key: str
    status: str                  # verified | unverified | missing
    source: str | None           # extracted field name(s), joined with " + " when an input is a sum
    reason: str = ""
    refs: list[dict] = field(default_factory=list)   # [{field, doc_id, page, period, period_months, status}] per source field

    @property
    def period_months(self) -> int | None:
        """Months covered, if every source field agrees; None when unknown or inconsistent."""
        ms = {r.get("period_months") for r in self.refs}
        return next(iter(ms)) if len(ms) == 1 else None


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
                sources: dict[str, str | list[str]] | None = None) -> dict[str, InputTrust]:
    F = {f.name: f for f in fields}
    out = {}
    for k, spec in (sources or INPUT_SOURCES).items():
        names = [_sign(n)[1] for n in _names(spec)]
        signs = [_sign(n)[0] for n in _names(spec)]
        parts = [(n, *field_trust(F.get(n), accepted)) for n in names]
        refs = []
        for n, st, _ in parts:
            f = F.get(n)
            pm = f.period_months if f else None
            basis = f.period_basis if f else None
            if f and pm is None:                         # older extractions: fall back to what the FY label implies
                pm = label_months(f.period); basis = "label" if pm else None
            refs.append(dict(field=n, sign=signs[names.index(n)], doc_id=f.doc_id if f else None, page=f.page if f else None,
                             period=f.period if f else None, period_months=pm, period_basis=basis, status=st))
        bad = [(n, st, why) for n, st, why in parts if st != "verified"]
        miss = [x for x in bad if x[1] == "missing"]
        if miss:
            st, why = "missing", "; ".join(f"{n}: {w}" if len(names) > 1 else w for n, _, w in miss)
        elif bad:
            st, why = "unverified", "; ".join(f"{n}: {w}" if len(names) > 1 else w for n, _, w in bad)
        else:
            st, why = "verified", "; ".join(w for _, _, w in parts if w)
        out[k] = InputTrust(k, st, " + ".join(("- " if sg < 0 else "") + n for n, sg in zip(names, signs)).replace("+ - ", "- "), why, refs)
    return out


def input_values(fields: list[ExtractedField], sources: dict[str, str | list[str]] | None = None) -> dict:
    """Numeric value of each calculation input (sum of its source fields), None unless every part has a number."""
    from decimal import Decimal
    F = {f.name: f for f in fields}
    out = {}
    for k, spec in (sources or INPUT_SOURCES).items():
        parts = [_sign(n) for n in _names(spec)]
        vals = [F[n].value if n in F else None for _, n in parts]
        out[k] = sum((sg * v for (sg, _), v in zip(parts, vals)), Decimal(0)) if vals and all(isinstance(v, Decimal) for v in vals) else None
    return out


def input_months(trust: dict[str, InputTrust]) -> dict[str, int | None]:
    """Actual period length (months) of each flow input, from the extracted fields' own period data."""
    return {k: t.period_months for k, t in trust.items() if k in FLOW_INPUTS}


def node_lineage(node: str, trust: dict[str, InputTrust]) -> dict[str, dict]:
    """Every root input a calculation depends on (through chains), with the document and page of each source field."""
    out = {}
    for t, _ in _walk(node, trust):
        out.setdefault(t.key, {"status": t.status, "fields": [dict(r) for r in t.refs]})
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
        m.lineage = node_lineage(m.metric, trust)
        out[m.metric] = st
    for n in DEPS:
        out.setdefault(n, node_status(n, trust))
    return out
