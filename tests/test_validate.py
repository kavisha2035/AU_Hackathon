from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
import pytest
from app.calc.engine import safe_div
from app.core.models import ExtractedField, ValidationStatus as V, ComplianceTest, CheckStatus as S
from app.ingest.registry import Registry
from app.validate import conflicts as c
from app.validate.report import build_report, blocking, write_xlsx

NOW = datetime(2026, 10, 13, tzinfo=timezone.utc)


def test_price_band_conflict_not_auto_picked():
    obs = c.price_band_observations((D(650), D(700), "rhp-001", 12), [(D(650), D(700), "ad-001", 1)],
                                    (D(650), D(710), "snap-001", None))
    cs = c.detect(obs)
    assert [x.field for x in cs] == ["price_band_upper"]       # lower agrees everywhere
    k = cs[0]
    assert len(k.observations) == 3 and not k.resolved and k.chosen is None
    assert k.suggested.source_type == "rhp"                    # hint only


def test_no_conflict_when_equal():
    obs = c.price_band_observations((D(650), D(700), "r", 1), [], (D("650.00"), D("700.0"), "n", None))
    assert c.detect(obs) == []


def test_anchor_line_level_and_resolution():
    obs = c.anchor_observations({"shares": D(100), "amount": D("255.36"), "investor_count": D(20)},
                                {"shares": D(100), "amount": D("255.30"), "investor_count": D(21)},
                                "anc-1", "snap-2", NOW)
    cs = c.detect(obs)
    assert sorted(x.field for x in cs) == ["anchor_amount", "anchor_investor_count"]
    k = next(x for x in cs if x.field == "anchor_amount")
    with pytest.raises(ValueError):
        c.resolve(k, 0, "rev", "  ")
    ev = c.resolve(k, 0, "rev", "Letter is the filing", version=2, now=NOW)
    assert k.resolved and k.chosen.value == D("255.36") and ev.reason and ev.version == 2 and ev.timestamp == NOW


def test_mcap_for_each_share_count():
    m = c.mcap_per_value({"rhp": D(100), "nse": D(110)}, D(10))
    assert m == {"rhp": D(1000), "nse": D(1100)}


def test_report_all_categories(tmp_path):
    f = tmp_path / "s.txt"; f.write_text("x")
    reg = Registry(tmp_path / "st")
    reg.register(f, "market_snapshot", "nse", retrieved_at=NOW - timedelta(hours=30))
    fields = [ExtractedField(name="promoter_pledge", status=V.MISSING),
              ExtractedField(name="pat", status=V.LOW_CONFIDENCE, confidence=.4, doc_id="rhp-001", page=9),
              ExtractedField(name="shares", status=V.CONFLICT, candidates=[{"source": "table", "value": "1"}])]
    k = c.detect(c.price_band_observations((D(1), D(2), "r", 1), [], (D(1), D(3), "n", None)))
    rows = build_report(fields, k, reg, [safe_div("m", D(1), D(0), "a/b", "x")],
                        [ComplianceTest(rule_id="BANK_HOLDING_MAX", clause="t", threshold="<1", actual="2",
                                        status=S.FAIL, scenario="A")], now=NOW)
    cats = {r["category"] for r in rows}
    assert cats == {"missing_field", "low_confidence", "extraction_mismatch", "conflicting_value",
                    "stale_market_data", "unsupported_calculation", "policy_breach"}
    assert blocking(rows)
    write_xlsx(rows, tmp_path / "e.xlsx")
    assert (tmp_path / "e.xlsx").exists()
