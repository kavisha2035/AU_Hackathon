"""Benchmark metrics, one function per evaluation criterion (UC2 section 6). Pure and unit-tested;
`run.py` feeds them real case data. Targets mirror the evaluation plan."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Callable
from app.core.models import CalculatedMetric, CheckStatus as S, ExtractedField, ValidationStatus as V
from app.core.verify import citation_ok

TARGETS = {  # criterion: (weight %, threshold in %, or None for demonstrated)
    "extraction_accuracy": (20, 95), "numerical_accuracy": (20, 100), "source_traceability": (15, 100),
    "policy_compliance": (15, 100), "output_completeness": (10, 90), "productivity": (10, 60),
    "usability_auditability": (10, None),
}


@dataclass
class Result:
    criterion: str
    score: float | None          # percent, or None when not measurable with the data given
    passed: bool | None
    detail: str
    rows: list[dict]

    @property
    def weight(self) -> int:
        return TARGETS[self.criterion][0]


def _res(criterion, score, detail, rows):
    thr = TARGETS[criterion][1]
    return Result(criterion, score, None if score is None else (score >= thr if thr is not None else score == 100),
                  detail, rows)


def _num(x):
    if isinstance(x, (int, float, Decimal)):
        return Decimal(str(x))
    try:
        return Decimal(str(x).replace(",", ""))
    except Exception:
        return None


def _same(a, b) -> bool:
    na, nb = _num(a), _num(b)
    if na is not None and nb is not None:
        return na == nb
    return str(a).strip().casefold() == str(b).strip().casefold()


# 1. Extraction accuracy ---------------------------------------------------------------------
def extraction_accuracy(gold: dict[str, dict], fields: list[ExtractedField]) -> Result:
    """Field-level match against a hand-labelled gold set.

    Gold entry keys: value (null = expected missing), status ("not_applicable" = the document says the item
    does not apply), contains (text fields: phrases that must all appear, case-insensitive), page (reported,
    never scored), provisional (label not yet verified against the document: shown but excluded from the score),
    reviewed (default true; `reviewed: false` = label read from the RHP by the AI assistant and not yet checked by a human:
    it is scored and reported separately and never counts toward the headline human-labelled score)."""
    F = {f.name: f for f in fields}
    rows, ok, n, uok, un = [], 0, 0, 0, 0
    for name, g in gold.items():
        f = F.get(name)
        exp = g.get("value")
        if g.get("status") == "not_applicable":
            got = None; match = f is not None and f.status == V.NOT_APPLICABLE
            exp = "not applicable"
        else:
            got = None if f is None or f.status in (V.MISSING, V.CONFLICT, V.NOT_APPLICABLE) else f.value
            if g.get("contains") is not None:
                match = got is not None and all(p.casefold() in str(got).casefold() for p in g["contains"])
            elif exp is None:
                match = got is None
            else:
                match = got is not None and _same(exp, got)
        prov = bool(g.get("provisional"))
        reviewed = g.get("reviewed", True)
        if not prov and reviewed:
            n += 1; ok += match
        elif not prov:
            un += 1; uok += match
        rows.append(dict(field=name, expected=exp, got=got, match=match, status=f.status.value if f else "absent",
                         provisional=prov, reviewed=reviewed, page_expected=g.get("page"), page_got=f.page if f else None,
                         page_match=(g.get("page") is None or (f is not None and f.page == g.get("page")))))
    excluded = [r["field"] for r in rows if r["provisional"]]
    detail = f"{ok}/{n} gold fields matched" + (f"; plus {uok}/{un} AI-labelled (not yet human-reviewed) labels matched, reported separately" if un else "") + (f"; {len(excluded)} provisional label(s) excluded: {', '.join(excluded)}" if excluded else "")
    return _res("extraction_accuracy", ok / n * 100 if n else None, detail, rows)


# 2. Numerical accuracy ----------------------------------------------------------------------
def reference_metrics(v: dict[str, Decimal | None]) -> dict[str, Fraction | None]:
    """Independent re-implementation using exact fractions (deliberately shares no code with calc.financials)."""
    q = {k: (None if x is None else Fraction(x)) for k, x in v.items()}
    def div(a, b):
        return None if a is None or b is None or b <= 0 else a / b
    g = q.get
    mcap = None if g("price") is None or g("shares") is None else g("price") * g("shares")
    ev = None if mcap is None or g("total_debt") is None or g("cash") is None else mcap + g("total_debt") - g("cash")
    growth = lambda c, p: None if c is None or p is None or p <= 0 else (c - p) / p
    return {
        "ebitda_margin": div(g("ebitda"), g("revenue")), "pat_margin": div(g("pat"), g("total_income")),
        "revenue_growth": growth(g("revenue"), g("prev_revenue")), "pat_growth": growth(g("pat"), g("prev_pat")),
        "debt_to_equity": div(g("total_debt"), g("net_worth")), "roe": div(g("pat"), None if g("net_worth") is None or g("prev_net_worth") is None else (g("net_worth") + g("prev_net_worth")) / 2),
        "roce": div(g("ebit"), g("capital_employed")), "eps": div(g("pat"), g("shares")),
        "pe": div(mcap, g("pat")), "price_to_book": div(mcap, g("net_worth")),
        "ev_to_ebitda": div(ev, g("ebitda")), "ev_to_sales": div(ev, g("revenue")),
        "mcap_to_sales": div(mcap, g("revenue")),
        "pe_lower_band": div(None if g("price_lo") is None or g("shares") is None else g("price_lo") * g("shares"), g("pat")),
    }


def numerical_accuracy(metrics: list[CalculatedMetric], inputs: dict[str, Decimal | None],
                       sample: dict[str, Decimal] | None = None, tol: Decimal = Decimal("1e-9")) -> Result:
    """(a) every system metric equals the independent exact recomputation;
    (b) when sample IPO Working values are supplied, every system metric also equals the sample (within `tol`)."""
    ref = reference_metrics(inputs); rows = []; ok = 0
    for m in metrics:
        r = ref.get(m.metric)
        if r is None:
            match = m.result is None                      # reference says not computable -> system must not produce a number
        else:
            match = m.result is not None and abs(Fraction(m.result) - r) <= Fraction(tol) * max(1, abs(r))
        row = dict(metric=m.metric, system=m.result, reference=None if r is None else float(r), match_reference=match)
        if sample is not None and m.metric in sample:
            s = sample[m.metric]
            row["sample"] = s
            row["match_sample"] = m.result is not None and abs(m.result - s) <= tol * max(1, abs(s))
            match = match and row["match_sample"]
        row["match"] = match; ok += match; rows.append(row)
    unmatched = len(sample or {}) - sum("sample" in r for r in rows)
    note = f"; {unmatched} sample metrics had no system counterpart" if unmatched > 0 else ""
    return _res("numerical_accuracy", ok / len(metrics) * 100 if metrics else None,
                f"{ok}/{len(metrics)} metrics match" + (" reference+sample" if sample else " reference only (no sample supplied)") + note, rows)


def fold_rows(res: Result, extra: list[dict], label: str) -> Result:
    """Add hand-verified expectation rows to a criterion: the score becomes matches / (existing checks + these)."""
    if not extra or res.score is None:
        return res
    total_rows = [r for r in res.rows]
    n_old = len(total_rows)
    ok_old = round(res.score / 100 * n_old) if n_old else 0
    ok_new = sum(1 for r in extra if r.get("match"))
    n = n_old + len(extra)
    return _res(res.criterion, (ok_old + ok_new) / n * 100,
                f"{res.detail}; plus {ok_new}/{len(extra)} {label}", total_rows + extra)


# 3. Source traceability ---------------------------------------------------------------------
def traceability(fields: list[ExtractedField], metrics: list[CalculatedMetric],
                 page_text: Callable[[str, int], str | None]) -> Result:
    """Every material fact (valued field, calculated metric) has file + page + passing citation check
    (fields) or formula + named inputs (metrics)."""
    rows, ok = [], 0
    for f in fields:
        if f.value is None:
            continue
        reason = None
        if not f.doc_id or not f.page:
            reason = "no file/page"
        else:
            txt = page_text(f.doc_id, f.page)
            if (f.excerpt or "").startswith("DERIVED (CALC)"):
                reason = None                  # computed in code; the excerpt names each input with its document and page
            elif txt is None:
                reason = "cited page unavailable"
            elif not isinstance(f.value, Decimal) and not isinstance(f.value, str):
                reason = "unsupported value type"
            elif not citation_ok(f.value, txt):
                reason = "value not found on cited page"
        ok += reason is None
        rows.append(dict(fact=f.name, kind="field", ok=reason is None, reason=reason or ""))
    for m in metrics:
        if m.result is None:
            continue
        good = bool(m.formula) and bool(m.inputs) and all(k for k in m.inputs)
        ok += good
        rows.append(dict(fact=m.metric, kind="calc", ok=good, reason="" if good else "missing formula/inputs"))
    return _res("source_traceability", ok / len(rows) * 100 if rows else None, f"{ok}/{len(rows)} material facts traceable", rows)


# 4. Policy compliance -----------------------------------------------------------------------
EXPECTED_GLOBAL = ["CREDIT_RATING", "MIN_MCAP", "PROFITABILITY", "FREE_FLOAT_MIN", "STOP_LOSS"]
EXPECTED_PER_SCENARIO = ["BANK_HOLDING_MAX", "INDUSTRY_GROUP_MAX", "ISSUER_LIMIT", "ANNUAL_IPO_LIMIT", "CAPMKT_EXPOSURE_LIMIT"]


def policy_coverage(tests, scenario_names: list[str], blocked: str | None,
                    mutation_failures: list[str]) -> Result:
    """All seven checks and all limits returned a status for every scenario, and blanking any input never
    produced PASS (mutation test)."""
    got = {(t.rule_id, t.scenario) for t in tests}
    expected = [(r, None) for r in EXPECTED_GLOBAL] + [(r, s) for s in scenario_names for r in EXPECTED_PER_SCENARIO]
    missing = [e for e in expected if e not in got]
    rows = [dict(rule=r, scenario=s, present=(r, s) in got) for r, s in expected]
    rows += [dict(rule="MUTATION", scenario=None, present=False, note=m) for m in mutation_failures]
    ok = len(expected) - len(missing)
    total = len(expected) + len(mutation_failures)
    return _res("policy_compliance", ok / total * 100 if total else None,
                f"{ok}/{len(expected)} checks returned a status; {len(mutation_failures)} missing-input leaks; "
                f"automated conclusion {'BLOCKED: ' + blocked if blocked else 'enabled'}", rows)


# dependency of each rule on inputs, for the missing-input mutation test
DEPENDS = {
    "price_lo": ["MIN_MCAP"], "price_hi": ["MIN_MCAP", "STOP_LOSS", "BANK_HOLDING_MAX"],
    "post_issue_shares": ["MIN_MCAP", "FREE_FLOAT_MIN", "BANK_HOLDING_MAX"], "ofs_shares": ["FREE_FLOAT_MIN"], "lot": ["BANK_HOLDING_MAX"],
    "pats": ["PROFITABILITY"], "ratings": ["CREDIT_RATING"],
}
EXPOSURE_DEPENDS = {"issuer_existing": "ISSUER_LIMIT", "issuer_limit": "ISSUER_LIMIT",
                    "annual_ipo_existing": "ANNUAL_IPO_LIMIT", "annual_ipo_limit": "ANNUAL_IPO_LIMIT",
                    "capmkt_existing": "CAPMKT_EXPOSURE_LIMIT", "capmkt_limit": "CAPMKT_EXPOSURE_LIMIT",
                    }   # industry_group_existing is optional: the Rs 50 cr limit is tested on the expected allotment alone (the row says existing exposure was not entered)


def missing_input_mutation(inputs, scenarios, exposure, run_all, cfg) -> list[str]:
    """Blank each input in turn; any dependent rule returning PASS is a leak. `cfg` must be unlocked (checksum
    set, rules verified) so real statuses, not the version-lock override, are exercised."""
    import copy
    leaks = []
    def run(i, sc, ex):
        tests, _ = run_all(i, sc, ex, cfg, cfg["policy_checksum"]); return tests
    for attr, rules in DEPENDS.items():
        i = copy.deepcopy(inputs); setattr(i, attr, [] if attr in ("pats", "ratings") else None)
        for t in run(i, scenarios, exposure):
            if t.rule_id in rules and t.status == S.PASS:
                leaks.append(f"{t.rule_id} passed with {attr} blank")
    for attr, rule in EXPOSURE_DEPENDS.items():
        e = copy.deepcopy(exposure); setattr(e, attr, None)
        for t in run(inputs, scenarios, e):
            if t.rule_id == rule and t.status == S.PASS:
                leaks.append(f"{rule} passed with {attr} blank")
    sc = [type(s)(s.name, None) for s in scenarios]
    for t in run(inputs, sc, exposure):
        if t.scenario and t.rule_id in EXPECTED_PER_SCENARIO and t.status == S.PASS:
            leaks.append(f"{t.rule_id} [{t.scenario}] passed with no bid amount")
    return leaks


# 5. Output completeness ---------------------------------------------------------------------
def output_completeness(sections, sample_titles: list[str] | None = None) -> Result:
    rows = [dict(section=s.title, populated=s.populated) for s in sections if s.key != "recommendation"]
    ok = sum(r["populated"] for r in rows)
    note = ""
    if sample_titles:
        have = {s.title.casefold() for s in sections}
        miss = [t for t in sample_titles if t.casefold() not in have]
        rows += [dict(section=t, populated=False, note="in sample IC Note, not in generated note") for t in miss]
        note = f"; {len(miss)} sample sections absent from our template"
    return _res("output_completeness", ok / len([r for r in rows if "note" not in r]) * 100,
                f"{ok} sections populated{note}", rows)


# 6. Productivity ----------------------------------------------------------------------------
def productivity(manual_minutes: float | None, system_seconds: float, review_minutes: float | None,
                 unsourced: bool = False) -> Result:
    """unsourced: the minutes came from a file with no record of who measured them and when. Such numbers are
    placeholders, so the criterion is NOT MEASURED rather than a pass built on invented figures."""
    if unsourced:
        return _res("productivity", None, "NOT MEASURED: the baseline minutes in the spec have no recorded source; add "
                    "`baseline: {manual_minutes, review_minutes, measured_by, measured_on}` from a real timed manual draft "
                    "or pass --manual-minutes / --review-minutes", [])
    if not manual_minutes or review_minutes is None:
        return _res("productivity", None, "supply --manual-minutes (analyst baseline) and --review-minutes", [])
    system = system_seconds / 60 + review_minutes
    saved = (1 - system / manual_minutes) * 100
    return _res("productivity", saved, f"manual {manual_minutes:.0f} min vs system {system:.1f} min "
                f"({system_seconds / 60:.1f} compute + {review_minutes:.0f} review)",
                [dict(manual_min=manual_minutes, system_min=round(system, 2), saved_pct=round(saved, 1))])


# 7. Usability and auditability --------------------------------------------------------------
def usability_audit(fields: list[ExtractedField]) -> Result:
    """Scripted mechanics: correct -> approve -> regenerate -> inspect version diff, on a scratch session.
    Approval blockers are bypassed here (this tests the mechanism, not this case's open exceptions)."""
    from app.audit.review import ReviewSession
    from app.core.models import Role
    steps = []
    def step(name, fn):
        try:
            steps.append(dict(step=name, ok=True, detail=str(fn() or ""))); return True
        except Exception as e:                               # noqa: BLE001
            steps.append(dict(step=name, ok=False, detail=f"{type(e).__name__}: {e}")); return False
    valued = [f for f in fields if f.value is not None and isinstance(f.value, Decimal)]
    if not valued:
        return _res("usability_auditability", None, "no valued numeric field to exercise", [])
    s = ReviewSession("bench", fields); name = valued[0].name; old = valued[0].value
    step("approve v1", lambda: s.approve("bench-approver", Role.APPROVER, []).action)
    step("correct with reason (opens v2)", lambda: s.correct(name, old + 1, "bench-reviewer", Role.REVIEWER, "benchmark change",
                                                              {"doc_id": valued[0].doc_id or "x", "page": valued[0].page or 1, "verified": True}).action)
    step("regenerate v2", lambda: len(s.regenerate("bench-reviewer")))
    def check_diff():
        changed = [x["field"] for x in s.diff(1, 2)]
        if changed != [name]:
            raise AssertionError(f"expected only {name}, got {changed}")
        return "1 change"

    def check_source():
        if s.original(name).value != old:
            raise AssertionError("source record was mutated")

    def check_audit():
        rows = [r for r in s.audit_rows(Role.APPROVER) if r["action"] == "correct"]
        if not rows or not all(r["rationale"] and r["before"] and r["after"] and r["source_file"] for r in rows):
            raise AssertionError("audit row missing before/after/rationale/source")

    step("version diff shows exactly the change", check_diff)
    step("original source untouched", check_source)
    step("audit log exports before/after/reason/source", check_audit)
    good = sum(x["ok"] for x in steps)
    return _res("usability_auditability", good / len(steps) * 100, f"{good}/{len(steps)} scripted steps succeeded", steps)


def weighted_score(results: list[Result]) -> tuple[float, float]:
    """(score, weight measured). Unmeasured criteria are excluded from the score, never counted as passes."""
    measured = [r for r in results if r.score is not None]
    w = sum(r.weight for r in measured)
    return (sum(min(r.score, 100) * r.weight for r in measured) / w if w else 0.0), w
