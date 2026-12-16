"""IPO Working (Excel). Calculation cells are live formulas over input cells; engine remains the
authority and is used to cross-check. Sheets: Extracted, Financials, Scenarios, Policy, Anchor, Exceptions, Sources, Documents."""
from __future__ import annotations
from decimal import Decimal
from datetime import datetime, timezone
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from app.core.models import ComplianceTest, Document, ExtractedField, Label

FMT_MONEY, FMT_SHARES, FMT_PCT, FMT_X, FMT_CONF, FMT_INR = '#,##0.00', '#,##0', '0.00%', '0.00"x"', '0.00', '#,##0.00'
PCT_METRICS = {"ebitda_margin", "pat_margin", "revenue_growth", "pat_growth", "roe", "roce"}
MULT_METRICS = {"debt_to_equity", "pe", "price_to_book", "ev_to_ebitda", "ev_to_sales", "mcap_to_sales", "pe_lower_band"}


def _unit_fmt(unit) -> str:
    """Display format for an extracted value, from its unit. Display only: the stored value is never rounded."""
    if unit == "shares": return FMT_SHARES
    if unit == "percent": return FMT_CONF
    return FMT_MONEY


def _finish(ws, widths: dict[int, float] | None = None, wrap: tuple[int, ...] = ()):
    """Bold header row, frozen under it, readable column widths."""
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.freeze_panes = "A2"
    for i in range(1, ws.max_column + 1):
        letter = get_column_letter(i)
        longest = max((len(str(c.value)) for c in ws[letter][:60] if c.value is not None), default=8)
        ws.column_dimensions[letter].width = (widths or {}).get(i, min(max(10, longest + 2), 60))

INPUTS = ["revenue", "ebitda", "pat", "total_debt", "net_worth", "ebit", "capital_employed", "shares", "price",
          "prev_revenue", "prev_pat", "cash", "total_income", "ronw_pct", "price_lo", "prev_net_worth"]
# name, input keys that must be present, denominator template (None = no division), numerator/expression template
RATIOS = [
    ("ebitda_margin", ["ebitda", "revenue"], "{revenue}", "{ebitda}/{revenue}"),
    ("pat_margin", ["pat", "total_income"], "{total_income}", "{pat}/{total_income}"),
    ("revenue_growth", ["revenue", "prev_revenue"], "{prev_revenue}", "({revenue}-{prev_revenue})/{prev_revenue}"),
    ("pat_growth", ["pat", "prev_pat"], "{prev_pat}", "({pat}-{prev_pat})/{prev_pat}"),
    ("debt_to_equity", ["total_debt", "net_worth"], "{net_worth}", "{total_debt}/{net_worth}"),
    ("roe", ["pat", "net_worth", "prev_net_worth"], "(({net_worth}+{prev_net_worth})/2)", "{pat}/(({net_worth}+{prev_net_worth})/2)"),
    ("roce", ["ebit", "capital_employed"], "{capital_employed}", "{ebit}/{capital_employed}"),
    ("eps", ["pat", "shares"], "{shares}", "{pat}/{shares}"),
    ("post_issue_mcap", ["price", "shares"], None, "{price}*{shares}"),
    ("pe", ["price", "shares", "pat"], "{pat}", "({price}*{shares})/{pat}"),
    ("price_to_book", ["price", "shares", "net_worth"], "{net_worth}", "({price}*{shares})/{net_worth}"),
    ("ev_to_ebitda", ["price", "shares", "total_debt", "cash", "ebitda"], "{ebitda}",
     "({price}*{shares}+{total_debt}-{cash})/{ebitda}"),
    ("ev_to_sales", ["price", "shares", "total_debt", "cash", "revenue"], "{revenue}",
     "({price}*{shares}+{total_debt}-{cash})/{revenue}"),
    ("mcap_to_sales", ["price", "shares", "revenue"], "{revenue}", "({price}*{shares})/{revenue}"),
    ("pe_lower_band", ["price_lo", "shares", "pat"], "{pat}", "({price_lo}*{shares})/{pat}"),
]
PB_NOTE = ("RHP net worth basis. The sample IC working shows 2.65x = market cap / (610.84 + 852.09 + 50.88 cr), which adds the offer-for-sale "
           "proceeds to net worth although the company receives none")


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


def _interim_sheet(wb, fields) -> None:
    """Three months ended 30 Jun 2026 beside the fiscal years. Values are the RHP's printed figures (cited); margins are live formulas.
    The interim column is NOT annualised and no other sheet reads it."""
    F = {f.name: f for f in fields}
    ws = wb.create_sheet("Interim")
    ws.append(["item (INR mn)", "Q1 FY27 (3M to 30 Jun 2026, NOT annualised)", "FY26", "FY25", "FY24", "source (Q1 FY27)", "page", "label"])
    rows = [("revenue_from_operations", "revenue"), ("ebitda", "EBITDA"), ("restated_pat", "PAT"), ("total_equity", "total equity (point in time)"),
            ("return_on_net_worth_pct", "RoNW % (as printed; not annualised)")]
    at = {}
    for base, label in rows:
        cells = []
        for per in ("q1fy27", "fy26", "fy25", "fy24"):
            f = F.get(f"{base}_{per}")
            cells.append(_num(f.value) if f is not None and f.value is not None else "MISSING")
        q = F.get(f"{base}_q1fy27")
        ws.append([label, *cells, q.doc_id if q is not None and q.value is not None else None, q.page if q is not None and q.value is not None else None,
                   Label.FACT.value])
        at[base] = ws.max_row
    ws.append([])
    for name, num in (("EBITDA margin (live formula)", "ebitda"), ("PAT margin on revenue (live formula)", "restated_pat")):
        r = ws.max_row + 1
        vals = []
        for col in "BCDE":
            n, d = f"{col}{at[num]}", f"{col}{at['revenue_from_operations']}"
            vals.append(f'=IF(AND(ISNUMBER({n}),ISNUMBER({d})),IF({d}>0,{n}/{d},"N/A"),"N/A")')
        ws.append([name, *vals, None, None, Label.CALC.value])
        for col in range(2, 6): ws.cell(r, col).number_format = "0.00%"
    ws.append(["Note: the three-month column is a part-year period; it is shown for information and excluded from every FY calculation.",
               None, None, None, None, None, None, Label.FACT.value])
    _finish(ws, {1: 40, 2: 30})


def _peers_sheet(wb, fields, peers: list[dict]) -> None:
    """Peer table of the RHP's Basis for Offer Price (cited values) with live P/E statistics that are checked against the RHP's own."""
    ws = wb.create_sheet("Peers")
    ws.append(["company", "basis", "revenue (INR mn)", "face value", "close price 7 Oct 2026", "P/E", "EPS basic", "EPS diluted", "RoNW %", "NAV", "page", "label"])
    num = lambda v: "NA" if v is None else float(v)
    for r in peers:
        ws.append([r["name"], r["basis"], num(r["revenue_inr_mn"]), num(r["face_value"]), num(r["close_price"]), num(r["pe"]), num(r["eps_basic"]),
                   num(r["eps_diluted"]), num(r["ronw_pct"]), num(r["nav"]), r["page"], Label.FACT.value])
    if not peers:
        ws.append(["MISSING: peer table not found in the RHP"]); _finish(ws); return
    peer_rows = [i for i, r in enumerate(peers, start=2) if r["name"] != "Our Company"]
    if peer_rows:
        a, z = min(peer_rows), max(peer_rows)
        rng = f"F{a}:F{z}"
        F = {f.name: f for f in fields}
        ws.append([])
        for label, fn, key in (("peer P/E highest (live)", "MAX", "industry_pe_highest"), ("peer P/E lowest (live)", "MIN", "industry_pe_lowest"),
                               ("peer P/E average (live)", "AVERAGE", "industry_pe_average")):
            r = ws.max_row + 1
            st = F.get(key)
            stated = _num(st.value) if st is not None and st.value is not None else "MISSING"
            ws.append([label, None, None, None, None, f"={fn}({rng})", "RHP states:", stated, f'=IF(ISNUMBER(H{r}),IF(ABS(F{r}-H{r})<0.01,"matches RHP","differs from RHP"),"RHP value missing")',
                       None, None, Label.CALC.value])
            ws.cell(r, 6).number_format = "0.00"
    _finish(ws, {1: 44})


def write_working(path, fields: list[ExtractedField], fin_inputs: dict[str, Decimal | None],
                  scenarios: list[tuple[str, Decimal | None]], limits: dict[str, tuple], tests: list[ComplianceTest],
                  anchor: dict | None, exceptions: list[dict], policy_info: dict | None = None,
                  documents: list[Document] | None = None, trust: dict | None = None,
                  version_info: dict | None = None, extras: dict | None = None) -> dict[str, str]:
    """limits: name -> (existing, limit) in INR. Returns map of metric -> formula cell for cross-checking."""
    wb = Workbook(); b = Font(bold=True)
    ws = wb.active; ws.title = "Extracted"
    ws.append(["field", "value", "unit", "period", "source_file", "page", "confidence", "status", "label"])
    for f in fields:
        ws.append([f.name, _num(f.value) if f.value is not None else "N/A", f.unit, f.period, f.doc_id, f.page,
                   f.confidence, f.status.value, Label.FACT.value])
        r = ws.max_row
        if isinstance(ws.cell(r, 2).value, (int, float)): ws.cell(r, 2).number_format = _unit_fmt(f.unit)
        ws.cell(r, 7).number_format = FMT_CONF
    _finish(ws)

    fs = wb.create_sheet("Financials"); fs.append(["input", "value (INR mn; shares in millions; price in INR)", "label", "source status", "status reason",
                                     "source document", "page", "period (months)"])
    T_in = (trust or {}).get("inputs", {}); T_nd = (trust or {}).get("nodes", {})
    def _show(st):      # display words; numbers are never changed by status
        return {"verified": "VERIFIED", "unverified": "UNVERIFIED", "not_calculated": "NOT CALCULATED", "missing": "MISSING"}.get(st, st)
    cell = {}
    for i, k in enumerate(INPUTS, start=2):
        v = fin_inputs.get(k); fs.cell(i, 1, k); fs.cell(i, 2, _num(v) if v is not None else None)
        fs.cell(i, 3, Label.FACT.value); cell[k] = f"$B${i}"
        fs.cell(i, 2).number_format = "#,##0.0000" if k == "shares" else FMT_MONEY
        t = T_in.get(k)
        if trust is not None:
            fs.cell(i, 4, _show(t["status"]) if t else "MISSING")
            fs.cell(i, 5, ((f"{t['source']}: " if t.get("source") else "") + t["reason"]).strip(": ") if t else "no extracted field is mapped to this input")
            refs = (t or {}).get("refs", [])
            fs.cell(i, 6, "; ".join(dict.fromkeys(str(r["doc_id"]) for r in refs if r.get("doc_id"))) or None)
            fs.cell(i, 7, "; ".join(dict.fromkeys(f"p{r['page']}" for r in refs if r.get("page"))) or None)
            fs.cell(i, 8, (t or {}).get("period_months"))
    r0 = len(INPUTS) + 4; fs.cell(r0 - 1, 1, "metric").font = b; fs.cell(r0 - 1, 2, "result (live formula)").font = b
    if trust is not None:
        fs.cell(r0 - 1, 4, "source status").font = b; fs.cell(r0 - 1, 5, "status reason").font = b
    out = {}
    for j, (name, req, den, tpl) in enumerate(RATIOS):
        r = r0 + j
        fs.cell(r, 1, name)
        flag = (trust or {}).get("exceptions", {}).get(name)
        if flag and flag.startswith(("non-comparable", "period length unknown", "not a full-year")):
            fs.cell(r, 2, flag)            # same refusal as the engine: a period mismatch is flagged, never calculated
        else:
            fs.cell(r, 2, ratio_formula(req, den, tpl, cell))
        fs.cell(r, 3, Label.CALC.value); out[name] = f"Financials!B{r}"
        if trust is not None:
            n = T_nd.get(name, {})
            fs.cell(r, 4, _show(n.get("status", "not assessed"))); fs.cell(r, 5, n.get("reason") or (PB_NOTE if name == "price_to_book" else None))
        fs.cell(r, 2).number_format = FMT_PCT if name in PCT_METRICS else FMT_X if name in MULT_METRICS else FMT_MONEY
    _finish(fs, {1: 22, 2: 44, 3: 10, 4: 16, 5: 90, 6: 30, 7: 14, 8: 16})
    if trust is not None and trust.get("lineage"):          # every calculation -> every input -> source document and page
        ls = wb.create_sheet("Lineage")
        ls.append(["calculation", "input", "input status", "source field", "document", "page", "period", "period (months)"])
        for node, roots in trust["lineage"].items():
            for key, info in roots.items():
                for r in (info["fields"] or [{}]):
                    ls.append([node, key, _show(info["status"]), r.get("field"), r.get("doc_id"), r.get("page"),
                               r.get("period"), r.get("period_months")])
        _finish(ls)
    for c in (fs.cell(r0 - 1, 1), fs.cell(r0 - 1, 2), fs.cell(r0 - 1, 4), fs.cell(r0 - 1, 5)): c.font = b

    sc = wb.create_sheet("Scenarios")
    sc.append(["limit", "existing", "limit_amount"] + [f"{n} bid" for n, _ in scenarios] + ["util/headroom per scenario →"])
    sc.append(["bid amount (INR, reviewer input)", None, None] + [_num(a) for _, a in scenarios])
    for i, (lim, (ex, cap)) in enumerate(limits.items(), start=3):
        sc.cell(i, 1, lim); sc.cell(i, 2, _num(ex)); sc.cell(i, 3, _num(cap))
        for k in range(len(scenarios)):
            col = 4 + k; L = sc.cell(2, col).column_letter
            sc.cell(i, col, f'=IF(OR(B{i}="",C{i}="",{L}$2=""),"manual review",'
                            f'(B{i}+{L}$2)/C{i})')       # utilisation
            sc.cell(i, col).number_format = FMT_PCT
        sc.cell(i, 2).number_format = FMT_SHARES; sc.cell(i, 3).number_format = FMT_SHARES
        # headroom rows follow
    base = 3 + len(limits) + 1
    sc.cell(base - 1, 1, "HEADROOM").font = b
    for i, lim in enumerate(limits):
        sc.cell(base + i, 1, f"{lim} headroom")
        for k in range(len(scenarios)):
            L = sc.cell(2, 4 + k).column_letter; r = 3 + i
            sc.cell(base + i, 4 + k, f'=IF(OR(B{r}="",C{r}="",{L}$2=""),"manual review",C{r}-(B{r}+{L}$2))')
            sc.cell(base + i, 4 + k).number_format = FMT_SHARES
    for k in range(len(scenarios)):
        sc.cell(2, 4 + k).number_format = FMT_SHARES
    _finish(sc, {1: 34})
    sc.cell(base - 1, 1).font = b

    po = wb.create_sheet("Policy"); po.append(["rule", "scenario", "clause", "threshold", "actual", "status", "note", "label"])
    for t in tests:
        po.append([t.rule_id, t.scenario, t.clause, t.threshold, t.actual, t.status.value, t.note, Label.CALC.value])
    if policy_info:                       # which policy the rules came from, and whether the uploaded policy matches it
        po.append([])
        po.append(["POLICY VERSION LOCK"]); po.cell(po.max_row, 1).font = b
        for k, lab in (("policy_version", "policy version"), ("policy_document", "policy document"), ("effective_date", "effective date"),
                       ("rules_version", "rules encoding version"), ("expected_checksum", "checksum rules were encoded from"),
                       ("uploaded_checksum", "checksum of uploaded policy"), ("checksum_match", "checksums match"),
                       ("rules_verified", "rules verified"), ("clauses_resolved", "clause references supplied"), ("rules_total", "rules total")):
            v = policy_info.get(k)
            po.append([lab, "not recorded" if v in (None, "") else v])
        if policy_info.get("unresolved_rules"):
            po.append(["clause TBD for", ", ".join(policy_info["unresolved_rules"])])

    _finish(po, {1: 34, 7: 60})

    an = wb.create_sheet("Anchor")
    an.append(["item", "value", "unit", "source_file", "page", "status", "label"])
    # 1. anchor data read from the offer documents (Prospectus, basis of allotment, anchor notice). A value the documents
    #    did not give is shown as MISSING, never as 0.
    anchor_fields = [f for f in fields if f.name.startswith("anchor_")]
    for f in anchor_fields:
        shown = "MISSING" if f.value is None and f.status.value == "missing" else \
            "NOT APPLICABLE" if f.status.value == "not_applicable" else (_num(f.value) if f.value is not None else "N/A")
        an.append([f.name, shown, f.unit, f.doc_id, f.page, f.status.value, Label.FACT.value])
        if isinstance(shown, (int, float)):
            an.cell(an.max_row, 2).number_format = FMT_SHARES if f.unit in ("shares", "count") else FMT_MONEY
    if not anchor_fields:
        an.append(["anchor data", "MISSING", None, None, None, "missing", Label.PENDING.value])
    # 2. reconciliations of those extracted figures
    FV = {f.name: f.value for f in fields if isinstance(f.value, Decimal)}
    ofs, emp = FV.get("offer_for_sale_shares"), FV.get("employee_reservation_shares")
    if ofs is not None and emp is not None:                      # offer structure implied by the SEBI category split, compared with the documents
        net = ofs - emp
        an.append(["net offer (OFS - employee reservation)", _num(net), "shares", None, None, "", Label.CALC.value])
        for nm, pct, key in (("QIB (incl. anchor)", 50, None), ("NII", 15, "nii_portion_shares"), ("retail", 35, "retail_portion_shares")):
            exp = net * pct / 100; doc = FV.get(key) if key else (FV["qib_portion_excl_anchor_shares"] + FV["anchor_shares"]
                  if FV.get("qib_portion_excl_anchor_shares") is not None and FV.get("anchor_shares") is not None else None)
            note = "not compared: document figure missing" if doc is None else ("within 1 share of the document" if abs(exp - doc) <= 1 else f"DIFFERS from the document ({_num(doc)})")
            an.append([f"{nm} {pct}% of net offer", _num(exp), "shares", None, None, note, Label.CALC.value])
    cats = [FV.get(f"anchor_alloc_{c}_shares") for c in ("fis_banks", "mf", "ic", "nbfc", "aif")]
    if anchor_fields:
        if None not in cats and FV.get("anchor_shares") is not None:
            tot = sum(cats, Decimal(0))
            an.append(["category allocations sum", _num(tot), "shares", None, None,
                       "matches anchor_shares" if tot == FV["anchor_shares"] else f"DIFFERS from anchor_shares ({_num(FV['anchor_shares'])})",
                       Label.CALC.value])
        else:
            an.append(["category allocations sum", "not calculated", None, None, None, "an allocation figure or anchor_shares is missing", Label.CALC.value])
        qib_total = FV.get("qib_portion_shares") or (FV["qib_portion_excl_anchor_shares"] + FV["anchor_shares"]
                                                      if FV.get("qib_portion_excl_anchor_shares") is not None and FV.get("anchor_shares") is not None else None)
        if FV.get("anchor_shares") is not None and qib_total:
            how = "" if FV.get("qib_portion_shares") else "QIB portion = QIB excluding anchor + anchor shares"
            an.append(["anchor shares as % of QIB portion", _num(FV["anchor_shares"] / qib_total), "ratio", None, None, how, Label.CALC.value])
            an.cell(an.max_row, 2).number_format = FMT_PCT
        else:
            an.append(["anchor shares as % of QIB portion", "not calculated", None, None, None, "anchor_shares or qib_portion_shares missing", Label.CALC.value])
    # 3. per-investor allocation analysis: from the anchor letter's investor table or from a list entered by a reviewer
    if anchor:
        for k, v in anchor.items():
            if isinstance(v, dict):
                for kk, vv in v.items(): an.append([f"{k}.{kk}", _num(vv), None, None, None, "", Label.CALC.value])
            elif k not in ("exceptions", "investors", "source"):
                an.append([k, _num(v), None, None, None, "", Label.CALC.value])
        an.append(["allocation list source", anchor.get("source") or "entered by a reviewer", None, None, None, "", Label.FACT.value])
        if anchor.get("investors"):
            an.append([]); an.append(["investor", "category", "shares", "amount (INR)", "share of anchor book %", "", ""])
            tot = sum((i["amount"] for i in anchor["investors"]), 0)
            for i in sorted(anchor["investors"], key=lambda i: i["amount"], reverse=True):
                an.append([i["investor"], i["category"], _num(i["shares"]), _num(i["amount"]), _num(i["amount"] / tot * 100) if tot else None, "", Label.FACT.value])
        for note in anchor.get("exceptions", []):
            an.append(["note", note, None, None, None, "", Label.CALC.value])
    else:
        an.append(["per-investor allocation analysis", "not calculated", None, None, None,
                   "no per-investor allocation list supplied and no registered anchor letter listed the investors; "
                   "register the anchor letter or enter the list through the anchor input", Label.PENDING.value])
    _finish(an, {1: 38, 2: 18, 6: 60})
    _interim_sheet(wb, fields)
    _peers_sheet(wb, fields, (extras or {}).get("peers") or [])
    ex = wb.create_sheet("Exceptions"); ex.append(["category", "item", "severity", "detail", "status"])
    for r in exceptions: ex.append([r[h] for h in ("category", "item", "severity", "detail", "status")])
    _finish(ex, {4: 70})
    so = wb.create_sheet("Sources"); so.append(["field", "source_file", "page", "excerpt"])
    for f in fields: so.append([f.name, f.doc_id, f.page, f.excerpt])
    _finish(so, {4: 80})
    dc = wb.create_sheet("Documents")      # document registry metadata: what each figure was read from
    dc.append(["doc_id", "file_name", "doc_type", "version", "source_owner", "confidentiality", "checksum", "ingested_at (UTC)",
               "retrieved_at (UTC)"])
    iso = lambda d: d.isoformat() if d else None
    for d in documents or []:
        dc.append([d.doc_id, d.file_name, d.doc_type, d.version or "not recorded", d.source_owner, d.confidentiality.value,
                   d.checksum, iso(d.ingested_at), iso(d.retrieved_at) or "n/a"])
    dc.append([])
    for k, v in (version_info or {}).items():       # which frozen version this workbook belongs to
        dc.append([k, v])
    dc.append(["workbook generated (UTC)", datetime.now(timezone.utc).isoformat(timespec="seconds")])
    _finish(dc, {7: 78})
    wb.save(str(path)); return out
