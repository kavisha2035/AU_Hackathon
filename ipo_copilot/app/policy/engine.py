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
    return _t("MIN_MCAP", st, f"{_plain(lo)}cr-{_plain(hi)}cr", f">= {_plain(threshold_cr)}cr", "tested at both band ends")


def profitability(pats: list[Decimal | None]):
    if len(pats) < 3 or any(p is None for p in pats):
        return _t("PROFITABILITY", S.MANUAL_REVIEW, None, "3 profitable years", "input missing")
    return _t("PROFITABILITY", S.FAIL if any(p <= 0 for p in pats) else S.PASS, pats, "3 profitable years")


def free_float(public_shares, post_issue_shares, min_pct=D(10)):
    if public_shares is None or not post_issue_shares:
        return _t("FREE_FLOAT_MIN", S.MANUAL_REVIEW, None, f">= {min_pct}%", "input missing")
    pct = public_shares / post_issue_shares * 100
    return _t("FREE_FLOAT_MIN", S.PASS if pct >= min_pct else S.FAIL, pct, f">= {min_pct}%")


def bank_holding(bid, price, post_issue_shares, scenario, max_pct=D(1)):
    if None in (bid, price, post_issue_shares) or price == 0 or post_issue_shares == 0:
        return _t("BANK_HOLDING_MAX", S.MANUAL_REVIEW, None, f"< {max_pct}%", "input missing", scenario)
    pct = (bid / price) / post_issue_shares * 100
    return _t("BANK_HOLDING_MAX", S.PASS if pct < max_pct else S.FAIL, pct, f"< {max_pct}%", scenario=scenario)


def stop_loss(issue_price):
    if issue_price is None:
        return _t("STOP_LOSS", S.MANUAL_REVIEW, None, "5% from acquisition", "input missing")
    return _t("STOP_LOSS", S.MONITORING, issue_price * D("0.95"), "5% from acquisition",
              "trigger price; not testable before listing")


def limit_check(rule_id, existing, proposed, limit, scenario):
    if None in (existing, proposed, limit) or limit == 0:
        return _t(rule_id, S.MANUAL_REVIEW, None, _plain(limit), "input missing", scenario)
    util, head = utilisation_headroom(existing, proposed, limit)
    return _t(rule_id, S.PASS if head >= 0 else S.FAIL, f"util={_plain(util)} headroom={_plain(head)}", _plain(limit),
              scenario=scenario)
