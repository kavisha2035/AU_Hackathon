"""Credit rating from a rating rationale: agency, grade, outlook and WHAT was rated (issuer vs bank facility).
A rating of bank facilities is kept as a facility rating: the policy rule needs the issuer rating and the rating engine
reports 'applicability unclear' for facility-only ratings, so a person decides, the code does not promote it."""
from __future__ import annotations
import re
from app.extract.multidoc import normalise_text

GRADE = r"(AAA|AA[+-]?|A[+-]?|BBB[+-]?|BB[+-]?|B[+-]?|C|D)"
AGENCY = r"(Crisil|CRISIL|ICRA|CARE|India Ratings|Brickwork|Acuite|ACUITE|Infomerics)"
RX = re.compile(rf"{AGENCY}\s+Ratings?\s+(?:Limited\s+)?has\s+(?:assigned|reaffirmed|revised)\s+its\s+[‘'\"]?(?:{AGENCY}\s+)?{GRADE}\s*/\s*"
                rf"(Stable|Positive|Negative|Developing)[^’'\"]*[’'\"]?\s+ratings?\s+to\s+the\s+([^.]{{0,120}}?)\s+of\s+", re.I)


def parse_rating(pages: dict[int, str]) -> list[dict]:
    out = []
    for pg in sorted(pages):
        t = normalise_text(pages[pg])
        for m in RX.finditer(t):
            what = m.group(5).lower()
            entity = "facility" if re.search(r"facilit|loan|debenture|instrument|commercial paper|bond", what) else "issuer"
            out.append({"agency": m.group(1).title() if m.group(1).isupper() else m.group(1), "grade": m.group(3).upper(), "outlook": m.group(4).lower(),
                        "entity": entity, "rated": m.group(5).strip(), "page": pg, "excerpt": t[max(0, m.start()):m.end() + 40]})
        if out:
            break
    return out
