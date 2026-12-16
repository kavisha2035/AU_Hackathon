"""Loads versioned rules (config), enforces the version lock, runs all seven checks and limits
for each bid scenario. Thresholds come from config, not code."""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal
import yaml
from app.core.models import CheckStatus as S, ComplianceTest
from app.policy import engine as pe, rating as rt

D, CR = Decimal, Decimal("1e7")


@dataclass
class Scenario:
    name: str
    amount: Decimal | None            # INR
    multiple: Decimal | None = None   # expected subscription multiple of the category (reviewer input)


@dataclass
class Exposure:                       # from Capital Market Exposure summary (INR); internal: never in prompts
    issuer_existing: Decimal | None = None
    annual_ipo_existing: Decimal | None = None
    capmkt_existing: Decimal | None = None
    industry_group_existing: Decimal | None = None
    issuer_limit: Decimal | None = None
    annual_ipo_limit: Decimal | None = None
    capmkt_limit: Decimal | None = None
    capmkt_limit_note: str = ""       # how the capital-market limit was obtained when it was not entered (DERIVED from the slide)


@dataclass
class IPOInputs:
    price_lo: Decimal | None = None
    price_hi: Decimal | None = None
    post_issue_shares: Decimal | None = None
    public_shares: Decimal | None = None
    pats: list = field(default_factory=list)          # preceding 3 years, oldest first
    ratings: list = field(default_factory=list)
    lot: Decimal | None = None
    ofs_shares: Decimal | None = None
    tech_led: bool = False
    rbi: dict | None = None                           # reviewer attestation {"status", "note"}


def shares_for(s: Scenario, price, lot):
    """(max_shares, allotment_shares): max = floor(bid / price / lot) * lot; allotment = floor(max / multiple / lot) * lot."""
    from math import floor
    if None in (s.amount, price, lot) or not price or not lot:
        return None, None
    mx = D(floor(s.amount / price / lot)) * lot
    if not s.multiple:
        return mx, None
    return mx, D(floor(mx / s.multiple / lot)) * lot


def load_rules(path="config/policy/rules.yaml") -> dict:
    cfg = yaml.safe_load(open(path, encoding="utf-8"))
    ids = [r.get("rule_id") for r in cfg.get("rules", [])]
    if not ids or len(set(ids)) != len(ids) or any(not i for i in ids):
        raise ValueError("policy rules: rule_id missing or duplicated")
    for r in cfg["rules"]:
        r.setdefault("clause", "TBD")                 # an absent clause is an unresolved clause, never a blank pass
    return cfg


def policy_info(cfg: dict, uploaded_checksum: str | None) -> dict:
    """Version-lock facts for display / audit: which policy the rules were encoded from, whether the uploaded policy
    is that document, and how many rules are verified and carry a real clause reference."""
    from app.policy.verify import is_unresolved
    rules = cfg["rules"]
    exp = cfg.get("policy_checksum")
    return {
        "policy_version": cfg.get("policy_version"), "policy_document": cfg.get("policy_document"),
        "effective_date": cfg.get("effective_date"), "rules_version": cfg.get("rules_version"),
        "expected_checksum": exp, "uploaded_checksum": uploaded_checksum,
        "checksum_match": bool(exp) and exp == uploaded_checksum,
        "rules_total": len(rules), "rules_verified": sum(1 for r in rules if r.get("verified")),
        "clauses_resolved": sum(1 for r in rules if not is_unresolved(r.get("clause"))),
        "unresolved_rules": [r["rule_id"] for r in rules if is_unresolved(r.get("clause"))],
    }


def overall_result(reason: str | None) -> str:
    """COMPLETE: every rule verified. PARTIAL: some rules unverified (only those are blocked). BLOCKED: policy checksum not matched."""
    return "COMPLETE" if not reason else "BLOCKED" if reason.startswith("policy checksum") else "PARTIAL"


def run_all(inp: IPOInputs, scenarios: list[Scenario], exp: Exposure, cfg: dict,
            uploaded_checksum: str | None) -> tuple[list[ComplianceTest], str | None]:
    """Returns (tests, blocked_reason). If blocked, every test is forced to MANUAL_REVIEW."""
    R = {r["rule_id"]: r for r in cfg["rules"]}
    th = lambda k, d: D(str(R[k]["threshold"])) if k in R and str(R[k]["threshold"]).replace(".", "").isdigit() else d
    price = inp.price_hi
    t: list[ComplianceTest] = []

    st, actual, why = rt.evaluate(inp.ratings)
    t.append(ComplianceTest(rule_id="CREDIT_RATING", clause="", threshold="BBB- stable", actual=actual, status=st, note=why))
    t.append(pe.min_mcap(inp.price_lo, inp.price_hi, inp.post_issue_shares, th("MIN_MCAP", D(2000))))
    t.append(pe.profitability(inp.pats, inp.tech_led))
    t.append(pe.free_float(inp.ofs_shares, inp.post_issue_shares, th("FREE_FLOAT_MIN", D(10))))
    t.append(pe.rbi_defaulter(inp.rbi))
    t.append(pe.stop_loss(price))
    for s in scenarios:
        mx, al = shares_for(s, price, inp.lot)
        t.append(pe.bank_holding(al, inp.post_issue_shares, s.name, th("BANK_HOLDING_MAX", D(1))))
        ind_lim = th("INDUSTRY_GROUP_MAX", D(50)) * CR
        alloc_val = None if s.amount is None or not s.multiple else s.amount / s.multiple      # expected allotment = bid / multiple
        t.append(pe.allotment_limit("INDUSTRY_GROUP_MAX", alloc_val, exp.industry_group_existing, ind_lim, s.name))
        t.append(pe.limit_check("ISSUER_LIMIT", exp.issuer_existing, s.amount, exp.issuer_limit, s.name))
        t.append(pe.limit_check("ANNUAL_IPO_LIMIT", exp.annual_ipo_existing, s.amount, exp.annual_ipo_limit, s.name))
        cm = pe.limit_check("CAPMKT_EXPOSURE_LIMIT", exp.capmkt_existing, s.amount, exp.capmkt_limit, s.name)
        if exp.capmkt_limit_note:
            cm.note = (cm.note + " " + exp.capmkt_limit_note).strip()
        t.append(cm)
    for x in t:
        r_ = R.get(x.rule_id, {})
        x.clause = r_.get("clause_ref") or r_.get("clause") or "TBD"     # clause_ref: heading + page as a reader cites it
    reason = None
    try:
        pe.assert_policy_ok(cfg.get("policy_checksum"), uploaded_checksum, cfg["rules"])
    except pe.PolicyBlocked as e:
        reason = str(e)
        gated = pe.gated_rules(cfg["rules"]) if not reason.startswith("policy checksum") else None   # None: policy identity unknown, gate all
        for x in t:
            if gated is None or x.rule_id in gated:      # only unverified rules are blocked; verified rules keep their computed result
                redacted = gated is not None and pe.is_unresolved(x.clause)
                if redacted:                             # clause redacted/unknown: show the figure as indicative only, offer no pass/fail
                    x.note = f"NOT VERIFIABLE (clause redacted in source); indicative, unverified: computed {x.status.value}. {x.note}".strip()
                    x.actual = None if x.actual is None else f"{x.actual} (indicative, unverified)"
                    if x.rule_id == "FREE_FLOAT_MIN":        # the 10% in the rule file is not from the supplied policy: no threshold, no verdict
                        x.threshold = "not stated (clause redacted)"
                        x.note = ("NOT VERIFIABLE (clause redacted in source); indicative, unverified: figure only, no threshold in the "
                                  "supplied policy. per sample IC note definition (OFS / post-issue shares)")
                    x.status = S.NOT_VERIFIABLE
                else:
                    x.note = f"BLOCKED ({reason}); computed {x.status.value}. {x.note}".strip()
                    x.status = S.MANUAL_REVIEW
    return t, reason
