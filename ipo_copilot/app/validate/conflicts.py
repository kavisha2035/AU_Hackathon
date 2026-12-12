"""Source hierarchy + conflict detection + reviewer resolution.
The hierarchy only ranks sources for display/suggestion. A conflict is never auto-resolved."""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from app.core.models import AuditEvent

# lower number = higher authority (UC2 Task 3)
RANK = {"rhp": 1, "prospectus": 1, "basis_for_offer_price": 2, "basis_of_allotment": 2, "post_offer_report": 2, "exchange_filing": 2, "issuer_filing": 2, "lead_manager_filing": 2,
        "anchor_letter": 3, "policy_extract": 4, "market_snapshot": 5, "price_band_ad": 5,
        "previous_note": 6}


@dataclass
class Observation:
    field: str
    value: Decimal | str
    source_type: str            # key of RANK
    doc_id: str
    page: int | None = None     # page or None for snapshots
    retrieved_at: datetime | None = None
    label: str = ""             # human label e.g. "NSE issue information"


@dataclass
class Conflict:
    field: str
    observations: list[Observation]
    resolved: bool = False
    chosen: Observation | None = None
    rationale: str | None = None
    reviewer: str | None = None
    resolved_at: datetime | None = None
    history: list = field(default_factory=list)      # earlier resolutions that were superseded by changed observations

    @property
    def suggested(self) -> Observation:
        """Highest-authority source, shown as a hint only."""
        return min(self.observations, key=lambda o: RANK.get(o.source_type, 99))


def _differs(a, b, tol: Decimal) -> bool:
    if isinstance(a, Decimal) and isinstance(b, Decimal):
        return abs(a - b) > tol
    return str(a).strip().lower() != str(b).strip().lower()


def detect(observations: list[Observation], tol: dict[str, Decimal] | None = None) -> list[Conflict]:
    """Group by field; any two sources disagreeing => one Conflict holding ALL observations."""
    tol = tol or {}
    by: dict[str, list[Observation]] = {}
    for o in observations:
        by.setdefault(o.field, []).append(o)
    out = []
    for f, obs in by.items():
        t = tol.get(f, Decimal(0))
        if any(_differs(obs[i].value, obs[j].value, t) for i in range(len(obs)) for j in range(i + 1, len(obs))):
            out.append(Conflict(f, obs))
    return out


def obs_sig(o: Observation) -> tuple:
    return (o.field, str(o.value), o.source_type, o.doc_id, o.page)


def _conflict_sig(c: Conflict) -> tuple:
    return tuple(sorted(obs_sig(o) for o in c.observations))


def reconcile(old: list[Conflict], new: list[Conflict]) -> tuple[list[Conflict], list[str]]:
    """Merge freshly detected conflicts with the existing ones WITHOUT losing a reviewer's recorded resolution.
      * same field, same observations, was resolved  -> the resolution (choice, rationale, reviewer, time) is carried over;
      * same field, observations changed, was resolved -> reopened (unresolved), the old resolution is kept in `history`;
      * resolved conflict whose observations no longer disagree -> kept as it was (the record is never discarded);
      * unresolved conflict that disappeared -> dropped, and named in the notes so the change is auditable.
    Returns (conflicts, notes)."""
    prev = {k.field: k for k in old}; out, notes = [], []
    for k in new:
        o = prev.get(k.field)
        if o is None:
            out.append(k); continue
        k.history = list(o.history)
        if o.resolved and _conflict_sig(o) == _conflict_sig(k):
            k.resolved, k.rationale, k.reviewer, k.resolved_at = True, o.rationale, o.reviewer, o.resolved_at
            k.chosen = next(x for x in k.observations if obs_sig(x) == obs_sig(o.chosen))
            notes.append(f"{k.field}: resolution kept")
        elif o.resolved:
            k.history.append(dict(chosen=f"{o.chosen.doc_id}:{o.chosen.value}", rationale=o.rationale, reviewer=o.reviewer,
                                  resolved_at=o.resolved_at.isoformat() if o.resolved_at else None))
            notes.append(f"{k.field}: observations changed, resolution by {o.reviewer} reopened (kept in history)")
        out.append(k)
    seen = {k.field for k in new}
    for f, o in prev.items():
        if f in seen:
            continue
        if o.resolved:
            out.append(o); notes.append(f"{f}: observations no longer disagree; resolution record retained")
        else:
            notes.append(f"{f}: unresolved conflict removed")
    return out, notes


def resolve(c: Conflict, chosen_index: int, reviewer: str, rationale: str,
            version: int = 1, now: datetime | None = None, role: str | None = None) -> AuditEvent:
    """Record reviewer's pick (value, rationale, source, timestamp). Rationale required."""
    if not rationale or not rationale.strip():
        raise ValueError("rationale is required to resolve a conflict")
    if not 0 <= chosen_index < len(c.observations):
        raise IndexError("chosen_index out of range")
    now = now or datetime.now(timezone.utc)
    c.chosen, c.rationale, c.reviewer, c.resolved_at, c.resolved = \
        c.observations[chosen_index], rationale.strip(), reviewer, now, True
    o = c.chosen
    return AuditEvent(actor=reviewer, action="resolve_conflict", timestamp=now, field=c.field, role=role,
                      before=" | ".join(f"{x.doc_id}:{x.value}" for x in c.observations),
                      after=f"{o.doc_id} p{o.page}: {o.value}", reason=rationale.strip(), version=version)


# ---- Tonbo-pack specific comparisons -------------------------------------------------

def price_band_observations(rhp: tuple, ads: list[tuple], nse: tuple) -> list[Observation]:
    """Each arg: (lower, upper, doc_id, page). Emits per-bound observations for hierarchy comparison."""
    out = []
    for kind, (lo, hi, doc, pg), st in [("rhp", rhp, "rhp")] + [("ad", a, "price_band_ad") for a in ads] \
            + [("nse", nse, "market_snapshot")]:
        out += [Observation("price_band_lower", lo, st, doc, pg, label=kind),
                Observation("price_band_upper", hi, st, doc, pg, label=kind)]
    return out


def anchor_observations(letter: dict, nse: dict, letter_doc: str, nse_doc: str, nse_time: datetime | None,
                        lines=("shares", "amount", "investor_count")) -> list[Observation]:
    """Line-level comparison: each line becomes its own field so differences show per line."""
    out = []
    for ln in lines:
        if ln in letter:
            out.append(Observation(f"anchor_{ln}", letter[ln], "anchor_letter", letter_doc, label="anchor letter"))
        if ln in nse:
            out.append(Observation(f"anchor_{ln}", nse[ln], "market_snapshot", nse_doc, retrieved_at=nse_time,
                                   label="NSE post-anchor"))
    return out


def mcap_per_value(shares_by_source: dict[str, Decimal], price: Decimal) -> dict[str, Decimal]:
    """Post-issue market cap for each candidate share count, so the reviewer sees both."""
    return {k: v * price for k, v in shares_by_source.items()}
