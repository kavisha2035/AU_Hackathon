"""Policy engine: seven checks + limits. Missing input => MANUAL_REVIEW, never PASS.
Unverified rules or checksum mismatch block the automated conclusion."""
from __future__ import annotations
from decimal import Decimal
from app.core.models import CheckStatus as S, ComplianceTest
from app.calc.engine import utilisation_headroom

D = Decimal
CR = D("1e7")


class PolicyBlocked(Exception):
    pass


def assert_policy_ok(rules_checksum: str | None, uploaded_checksum: str | None, rules: list[dict]) -> None:
    if not rules_checksum or rules_checksum != uploaded_checksum:
        raise PolicyBlocked("policy checksum mismatch or not set")
    bad = [r["rule_id"] for r in rules if not r.get("verified")]
    if bad:
        raise PolicyBlocked(f"unverified rules: {bad}")
    from app.policy.verify import is_unresolved       # a rule flagged verified must also carry a real clause reference
    noclause = [r["rule_id"] for r in rules if is_unresolved(r.get("clause"))]
    if noclause:
        raise PolicyBlocked(f"clause reference missing (TBD) for rules: {noclause}")


def gated_rules(rules: list[dict]) -> set[str]:
    """Rules whose result cannot be concluded: not verified, or verified without a real clause reference."""
    from app.policy.verify import is_unresolved
    return {r["rule_id"] for r in rules if not r.get("verified") or is_unresolved(r.get("clause"))}


def _plain(x) -> str:
    """Decimal as plain digits (never 5E+8 / 1.0E+9), for thresholds and results a reviewer reads."""
    if isinstance(x, Decimal):
        return format(x, "f") if "E" in str(x) else str(x)
    if isinstance(x, (list, tuple)):
        return "[" + ", ".join(_plain(i) for i in x) + "]"          # not "[Decimal('685.43'), ...]"
    return str(x)


def _t(rule, status, actual, thr, note="", scenario=None, clause="TBD"):
    return ComplianceTest(rule_id=rule, clause=clause, threshold=thr,
                          actual=None if actual is None else _plain(actual), status=status,
                          note=note, scenario=scenario)


def min_mcap(price_lo, price_hi, shares, threshold_cr=D(2000)):
    if None in (price_lo, price_hi, shares):
        return _t("MIN_MCAP", S.MANUAL_REVIEW, None, f">= {_plain(threshold_cr)}cr", "input missing")
    lo, hi = price_lo * shares / CR, price_hi * shares / CR
    if lo >= threshold_cr:
        st = S.PASS
    elif hi < threshold_cr:
        st = S.FAIL
    else:
        st = S.CONDITIONAL
    return _t("MIN_MCAP", st, f"{lo:.2f}cr-{hi:.2f}cr", f">= {_plain(threshold_cr)}cr", "tested at both band ends")


def profitability(pats: list[Decimal | None], tech_led: bool = False):
    n = 2 if tech_led else 3                   # policy: 3 years, 2 for tech-led companies (reviewer says which applies)
    thr = f"{n} profitable years" + (" (tech-led, reviewer input)" if tech_led else "")
    pats = list(pats)[-n:]
    if len(pats) < n or any(p is None for p in pats):
        return _t("PROFITABILITY", S.MANUAL_REVIEW, None, thr, "input missing")
    return _t("PROFITABILITY", S.FAIL if any(p <= 0 for p in pats) else S.PASS, pats, thr)


def free_float(ofs_shares, post_issue_shares, min_pct=D(10)):
    """Free float = offer-for-sale shares / post-issue shares, per the sample IC note's definition."""
    if ofs_shares is None or not post_issue_shares:
        return _t("FREE_FLOAT_MIN", S.MANUAL_REVIEW, None, f">= {min_pct}%", "input missing")
    pct = ofs_shares / post_issue_shares * 100
    return _t("FREE_FLOAT_MIN", S.PASS if pct >= min_pct else S.FAIL, f"{pct:.4f}%", f">= {min_pct}%", "per sample IC note definition (OFS / post-issue shares)")


def bank_holding(allot_shares, post_issue_shares, scenario, max_pct=D(1)):
    """Holding after allotment (expected allotment shares), not the bid."""
    if None in (allot_shares, post_issue_shares) or post_issue_shares == 0:
        return _t("BANK_HOLDING_MAX", S.MANUAL_REVIEW, None, f"< {max_pct}%", "allotment needs bid, lot size and expected subscription multiple", scenario)
    pct = allot_shares / post_issue_shares * 100
    return _t("BANK_HOLDING_MAX", S.PASS if pct < max_pct else S.FAIL, f"{pct:.4f}%", f"< {max_pct}%", scenario=scenario)


def rbi_defaulter(att):
    """att: {"status": "pass"|"fail", "note": str} entered by a reviewer; nothing entered => manual review."""
    if not att or att.get("status") not in ("pass", "fail"):
        return _t("RBI_DEFAULTER", S.MANUAL_REVIEW, None, "not in RBI defaulter list", "reviewer attestation not entered")
    return _t("RBI_DEFAULTER", S.PASS if att["status"] == "pass" else S.FAIL, att["status"], "not in RBI defaulter list",
              "reviewer attestation: " + (att.get("note") or "no note"))


def stop_loss(issue_price):
    if issue_price is None:
        return _t("STOP_LOSS", S.MANUAL_REVIEW, None, "5% from acquisition", "input missing")
    return _t("STOP_LOSS", S.MONITORING, issue_price * D("0.95"), "5% from acquisition",
              "trigger price; not testable before listing")


def _cr(x):
    return "None" if x is None else f"{_plain(x / CR)}cr"


def is_unresolved(clause):
    from app.policy.verify import is_unresolved as _u
    return _u(clause)


def allotment_limit(rule_id, allot_value, existing, limit, scenario):
    """Rs-limit on the amount ALLOTTED (policy wording: 'in terms of allotment'): expected allotment (bid / multiple) plus any existing
    industry/group exposure that was entered. Existing exposure is never assumed to be zero; the note says when it was not entered."""
    if allot_value is None or limit in (None, 0):
        return _t(rule_id, S.MANUAL_REVIEW, None, _cr(limit), "needs bid amount and expected subscription multiple", scenario)
    total = allot_value + (existing or 0)
    note = "" if existing is not None else "existing industry/group exposure not entered: expected allotment alone tested"
    return _t(rule_id, S.PASS if total <= limit else S.FAIL, f"allotment {allot_value / CR:.2f}cr" + ("" if existing is None else f" + existing {existing / CR:.2f}cr"),
              "<= " + _cr(limit), note, scenario)


def limit_check(rule_id, existing, proposed, limit, scenario):
    if None in (existing, proposed, limit) or limit == 0:
        return _t(rule_id, S.MANUAL_REVIEW, None, _cr(limit), "input missing", scenario)
    util, head = utilisation_headroom(existing, proposed, limit)
    return _t(rule_id, S.PASS if head >= 0 else S.FAIL, f"util={util * 100:.2f}% headroom={head / CR:.2f}cr", _cr(limit),
              scenario=scenario)
