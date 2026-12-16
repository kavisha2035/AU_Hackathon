"""Anchor analysis: top-10 share, category split, share of QIB portion, lock-in split."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal

D = Decimal
CATEGORIES = ("mutual_fund", "foreign", "insurer", "other")


@dataclass
class Allocation:
    investor: str
    category: str            # one of CATEGORIES
    shares: Decimal
    amount: Decimal
    shares_30d: Decimal = D(0)   # locked 30 days
    shares_90d: Decimal = D(0)   # locked 90 days


def _pct(n, d):
    return None if not d else n / d * 100


def analyse(allocs: list[Allocation], qib_portion_shares: Decimal | None = None) -> dict:
    exc: list[str] = []
    lockin_given = any(a.shares_30d + a.shares_90d for a in allocs)         # no lock-in split supplied at all => not calculated
    for a in allocs:
        if a.category not in CATEGORIES:
            raise ValueError(f"unknown category {a.category}")
        if lockin_given and a.shares_30d + a.shares_90d != a.shares:
            exc.append(f"lock-in split does not sum to shares for {a.investor}")
    total_sh = sum((a.shares for a in allocs), D(0))
    total_amt = sum((a.amount for a in allocs), D(0))
    ranked = sorted(allocs, key=lambda a: a.amount, reverse=True)
    top10, top5 = ranked[:10], ranked[:5]
    domestic = sum((a.amount for a in allocs if a.category in ("mutual_fund", "insurer")), D(0))
    split = {c: _pct(sum((a.amount for a in allocs if a.category == c), D(0)), total_amt) for c in CATEGORIES}
    return {
        "total_shares": total_sh, "total_amount": total_amt, "investor_count": len(allocs),
        "top10_share_pct": _pct(sum((a.amount for a in top10), D(0)), total_amt),
        "top5_share_pct": _pct(sum((a.amount for a in top5), D(0)), total_amt),
        "domestic_institutional_pct": _pct(domestic, total_amt),       # mutual funds + insurers as classified by the source only
        "mutual_fund_scheme_count": sum(1 for a in allocs if a.category == "mutual_fund"),
        "category_split_pct": split,
        "anchor_share_of_qib_pct": _pct(total_sh, qib_portion_shares) if qib_portion_shares else None,
        "lockin_30d_pct": _pct(sum((a.shares_30d for a in allocs), D(0)), total_sh) if lockin_given else None,
        "lockin_90d_pct": _pct(sum((a.shares_90d for a in allocs), D(0)), total_sh) if lockin_given else None,
        "exceptions": exc + ([] if lockin_given else ["lock-in split by investor not supplied: lock-in percentages not calculated"]) + ([] if qib_portion_shares else ["QIB portion missing: anchor share of QIB not computed"]),
    }
