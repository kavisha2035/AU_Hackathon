"""Credit-rating rule: first decide WHICH rating applies (issuer vs bank facility), then test BBB- stable."""
from __future__ import annotations
from dataclasses import dataclass
from app.core.models import CheckStatus as S

SCALE = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B+", "B", "B-",
         "C", "D"]  # best -> worst


@dataclass
class Rating:
    grade: str
    outlook: str            # "stable" | "positive" | "negative" | ...
    entity: str             # "issuer" | "facility"
    agency: str = ""
    source: str = ""        # document and page the rating was read from; "" = entered by a person


def applicable(ratings: list[Rating]) -> tuple[Rating | None, str]:
    """Issuer rating wins. Facility-only, none, or disagreeing issuer ratings => cannot decide."""
    issuer = [r for r in ratings if r.entity == "issuer"]
    if len({(r.grade, r.outlook) for r in issuer}) == 1:
        return issuer[0], "issuer rating applies"
    if len(issuer) > 1:
        return None, "issuer ratings disagree"
    return None, "only facility ratings or none: applicability unclear" if ratings else "no rating provided"


def evaluate(ratings: list[Rating], min_grade="BBB-", outlook="stable") -> tuple[S, str | None, str]:
    r, why = applicable(ratings)
    if r is None:
        fac = [x for x in ratings if x.entity == "facility"]
        if fac and not [x for x in ratings if x.entity == "issuer"] and len({(x.grade, x.outlook) for x in fac}) == 1 \
                and fac[0].grade in SCALE and SCALE.index(fac[0].grade) <= SCALE.index(min_grade) and fac[0].outlook.lower() == outlook:
            return S.CONDITIONAL, f"{fac[0].grade} {fac[0].outlook} (facility rating)", "pass if reviewer accepts the facility rating as the issuer rating"
        return S.MANUAL_REVIEW, None, why
    if r.grade not in SCALE:
        return S.MANUAL_REVIEW, f"{r.grade} {r.outlook}", f"unrecognised grade {r.grade}"
    ok = SCALE.index(r.grade) <= SCALE.index(min_grade) and r.outlook.lower() == outlook
    return (S.PASS if ok else S.FAIL), f"{r.grade} {r.outlook}", why
