"""IPO Working (Excel). Calculation cells are live formulas over input cells; engine remains the
authority and is used to cross-check. Sheets: Extracted, Financials, Scenarios, Policy, Anchor, Exceptions."""
from __future__ import annotations
from decimal import Decimal
from openpyxl import Workbook
from openpyxl.styles import Font
from app.core.models import ComplianceTest, ExtractedField, Label

INPUTS = ["revenue", "ebitda", "pat", "total_debt", "net_worth", "ebit", "capital_employed", "shares", "price",
          "prev_revenue", "prev_pat", "cash"]
# name, input keys that must be present, denominator template (None = no division), numerator/expression template
RATIOS = [
    ("ebitda_margin", ["ebitda", "revenue"], "{revenue}", "{ebitda}/{revenue}"),
    ("pat_margin", ["pat", "revenue"], "{revenue}", "{pat}/{revenue}"),
    ("revenue_growth", ["revenue", "prev_revenue"], "{prev_revenue}", "({revenue}-{prev_revenue})/{prev_revenue}"),
    ("pat_growth", ["pat", "prev_pat"], "{prev_pat}", "({pat}-{prev_pat})/{prev_pat}"),
    ("debt_to_equity", ["total_debt", "net_worth"], "{net_worth}", "{total_debt}/{net_worth}"),
    ("roe", ["pat", "net_worth"], "{net_worth}", "{pat}/{net_worth}"),
    ("roce", ["ebit", "capital_employed"], "{capital_employed}", "{ebit}/{capital_employed}"),
    ("eps", ["pat", "shares"], "{shares}", "{pat}/{shares}"),
    ("post_issue_mcap", ["price", "shares"], None, "{price}*{shares}"),
    ("pe", ["price", "shares", "pat"], "{pat}", "({price}*{shares})/{pat}"),
    ("price_to_book", ["price", "shares", "net_worth"], "{net_worth}", "({price}*{shares})/{net_worth}"),
    ("ev_to_ebitda", ["price", "shares", "total_debt", "cash", "ebitda"], "{ebitda}",
     "({price}*{shares}+{total_debt}-{cash})/{ebitda}"),
    ("ev_to_sales", ["price", "shares", "total_debt", "cash", "revenue"], "{revenue}",
     "({price}*{shares}+{total_debt}-{cash})/{revenue}"),
]


def ratio_formula(req: list[str], den: str | None, expr: str, cell: dict[str, str]) -> str:
    """Same flags as the Python engine: missing input, division by zero, negative denominator. Never a number."""
    body = expr.format(**cell)
    if den is not None:
        d = den.format(**cell)
        body = f'IF({d}=0,"division by zero",IF({d}<0,"negative denominator",{body}))'
    miss = ",".join(f'{cell[k]}=""' for k in req)
    return f'=IF(OR({miss}),"input missing",{body})'


def _num(v):
    return float(v) if isinstance(v, Decimal) else v


def write_working(path, fields: list[ExtractedField], fin_inputs: dict[str, Decimal | None],
                  scenarios: list[tuple[str, Decimal | None]], limits: dict[str, tuple], tests: list[ComplianceTest],
                  anchor: dict | None, exceptions: list[dict]) -> dict[str, str]:
    """limits: name -> (existing, limit) in INR. Returns map of metric -> formula cell for cross-checking."""
    wb = Workbook(); b = Font(bold=True)
    ws = wb.active; ws.title = "Extracted"
    ws.append(["field", "value", "unit", "period", "source_file", "page", "confidence", "status", "label"])
    for f in fields:
        ws.append([f.name, _num(f.value) if f.value is not None else "N/A", f.unit, f.period, f.doc_id, f.page,
                   f.confidence, f.status.value, Label.FACT.value])

    fs = wb.create_sheet("Financials"); fs.append(["input", "value (INR mn; shares in millions; price in INR)", "label"])
    cell = {}
    for i, k in enumerate(INPUTS, start=2):
        v = fin_inputs.get(k); fs.cell(i, 1, k); fs.cell(i, 2, _num(v) if v is not None else None)
        fs.cell(i, 3, Label.FACT.value); cell[k] = f"$B${i}"
    r0 = len(INPUTS) + 4; fs.cell(r0 - 1, 1, "metric").font = b; fs.cell(r0 - 1, 2, "result (live formula)").font = b
    out = {}
    for j, (name, req, den, tpl) in enumerate(RATIOS):
        r = r0 + j
        fs.cell(r, 1, name)
        fs.cell(r, 2, ratio_formula(req, den, tpl, cell))
        fs.cell(r, 3, Label.CALC.value); out[name] = f"Financials!B{r}"

    sc = wb.create_sheet("Scenarios")
    sc.append(["limit", "existing", "limit_amount"] + [f"{n} bid" for n, _ in scenarios] + ["util/headroom per scenario →"])
    sc.append(["bid amount (INR, reviewer input)", None, None] + [_num(a) for _, a in scenarios])
    for i, (lim, (ex, cap)) in enumerate(limits.items(), start=3):
        sc.cell(i, 1, lim); sc.cell(i, 2, _num(ex)); sc.cell(i, 3, _num(cap))
        for k in range(len(scenarios)):
            col = 4 + k; L = sc.cell(2, col).column_letter
            sc.cell(i, col, f'=IF(OR(B{i}="",C{i}="",{L}$2=""),"manual review",'
                            f'(B{i}+{L}$2)/C{i})')       # utilisation
        # headroom rows follow
    base = 3 + len(limits) + 1
    sc.cell(base - 1, 1, "HEADROOM").font = b
    for i, lim in enumerate(limits):
        sc.cell(base + i, 1, f"{lim} headroom")
        for k in range(len(scenarios)):
            L = sc.cell(2, 4 + k).column_letter; r = 3 + i
            sc.cell(base + i, 4 + k, f'=IF(OR(B{r}="",C{r}="",{L}$2=""),"manual review",C{r}-(B{r}+{L}$2))')

    po = wb.create_sheet("Policy"); po.append(["rule", "scenario", "clause", "threshold", "actual", "status", "note", "label"])
    for t in tests:
        po.append([t.rule_id, t.scenario, t.clause, t.threshold, t.actual, t.status.value, t.note, Label.CALC.value])

    an = wb.create_sheet("Anchor")
    for k, v in (anchor or {}).items():
        if isinstance(v, dict):
            for kk, vv in v.items(): an.append([f"{k}.{kk}", _num(vv)])
        elif k != "exceptions": an.append([k, _num(v)])
    ex = wb.create_sheet("Exceptions"); ex.append(["category", "item", "severity", "detail", "status"])
    for r in exceptions: ex.append([r[h] for h in ("category", "item", "severity", "detail", "status")])
    so = wb.create_sheet("Sources"); so.append(["field", "source_file", "page", "excerpt"])
    for f in fields: so.append([f.name, f.doc_id, f.page, f.excerpt])
    wb.save(str(path)); return out
