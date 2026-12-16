"""Workbook presentation + registry metadata: bold headers on every sheet, number formats by kind, Documents sheet."""
from datetime import datetime, timezone
from decimal import Decimal as D

from openpyxl import load_workbook

from app.core.models import ExtractedField, ValidationStatus as V, Document, Confidentiality
from app.generate.working import write_working

FIN = {"revenue": D("2100"), "ebitda": D("510"), "pat": D("310"), "total_debt": D("400"), "net_worth": D("1800"),
       "ebit": D("450"), "capital_employed": D("2300"), "shares": D("57.2821"), "price": D("700"),
       "prev_revenue": D("1500"), "prev_pat": D("200"), "cash": D("150")}


def build(tmp_path, docs=True):
    fields = [ExtractedField(name="total_assets_fy26", value=D("7824.98"), unit="INR_mn", period="FY26", doc_id="rhp-001", page=92,
                             confidence=0.97, status=V.VERIFIED, excerpt="Total Assets"),
              ExtractedField(name="post_issue_shares", value=D("57282100"), unit="shares", doc_id="rhp-001", page=111, confidence=0.8, status=V.VERIFIED),
              ExtractedField(name="price_band_upper", status=V.MISSING)]
    d = Document(doc_id="rhp-001", file_name="rhp.pdf", doc_type="rhp", version="RHP dated 2026-10-10", source_owner="issuer",
                 confidentiality=Confidentiality.PUBLIC, checksum="sha256:abc123", ingested_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc))
    p = tmp_path / "w.xlsx"
    write_working(p, fields, FIN, [("A", D("4e7"))], {"issuer": (D("1000"), D("5000"))}, [], {"x": 1},
                  [{"category": "c", "item": "i", "severity": "s", "detail": "d", "status": "open"}],
                  documents=[d] if docs else None)
    return load_workbook(p)


def test_every_sheet_has_bold_frozen_header(tmp_path):
    wb = build(tmp_path)
    assert wb.sheetnames == ["Extracted", "Financials", "Scenarios", "Policy", "Anchor", "Interim", "Peers", "Exceptions", "Sources", "Documents"]
    for ws in wb:
        assert all(c.font.bold for c in ws[1] if c.value is not None), ws.title
        assert ws.freeze_panes == "A2", ws.title


def test_number_formats_by_kind(tmp_path):
    wb = build(tmp_path)
    ex = {r[0].value: r for r in wb["Extracted"].iter_rows(min_row=2)}
    assert ex["total_assets_fy26"][1].number_format == "#,##0.00"          # money
    assert ex["post_issue_shares"][1].number_format == "#,##0"              # shares
    assert ex["total_assets_fy26"][6].number_format == "0.00"               # confidence
    assert ex["price_band_upper"][1].value == "N/A"                         # missing stays N/A, no number format forced
    fs = {r[0].value: r[1] for r in wb["Financials"].iter_rows(min_row=2) if r[0].value}
    assert fs["shares"].number_format == "#,##0.0000"
    assert fs["ebitda_margin"].number_format == "0.00%" and fs["roe"].number_format == "0.00%" and fs["revenue_growth"].number_format == "0.00%"
    assert fs["pe"].number_format == '0.00"x"' and fs["debt_to_equity"].number_format == '0.00"x"' and fs["ev_to_sales"].number_format == '0.00"x"'
    assert fs["eps"].number_format == "#,##0.00" and fs["post_issue_mcap"].number_format == "#,##0.00"
    sc = wb["Scenarios"]
    assert sc["D3"].number_format == "0.00%" and sc["B3"].number_format == "#,##0" and sc["D2"].number_format == "#,##0"
    assert sc["D5"].number_format == "#,##0"                                  # headroom


def test_values_are_not_rounded_by_formatting(tmp_path):
    wb = build(tmp_path)
    assert wb["Extracted"]["B2"].value == 7824.98 and wb["Financials"]["B9"].value == 57.2821


def test_documents_sheet_records_registry_metadata(tmp_path):
    ws = build(tmp_path)["Documents"]
    hdr = [c.value for c in ws[1]]
    assert hdr[:7] == ["doc_id", "file_name", "doc_type", "version", "source_owner", "confidentiality", "checksum"]
    row = dict(zip(hdr, [c.value for c in ws[2]]))
    assert row["doc_id"] == "rhp-001" and row["checksum"] == "sha256:abc123" and row["version"] == "RHP dated 2026-10-10"
    assert row["ingested_at (UTC)"].startswith("2026-01-02T03:04:05") and row["retrieved_at (UTC)"] == "n/a"
    last = [[c.value for c in r] for r in ws.iter_rows(min_row=3)]
    assert any(r and r[0] == "workbook generated (UTC)" and r[1] for r in last)


def test_documents_sheet_absent_data_is_explicit(tmp_path):
    ws = build(tmp_path, docs=False)["Documents"]
    assert ws.max_row <= 3 and ws["A2"].value is None or ws["A2"].value == "workbook generated (UTC)" or ws["A3"].value == "workbook generated (UTC)"
