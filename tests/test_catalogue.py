"""Field catalogue (>= 100 fields), series expansion, negative-number citations, gold-label scoring, and the
real-RHP accounting identities (skipped when the 8 MB RHP is not at the repository root)."""
import tempfile
from decimal import Decimal as D
from pathlib import Path

import pytest
import yaml

from app.benchmark import metrics as M
from app.core.models import ExtractedField, ValidationStatus as V
from app.core.verify import citation_ok
from app.extract.extractor import describe, load_fields

RHP = Path(__file__).resolve().parents[1] / "Red-Herring-Prospectus.pdf"
GOLD = Path(__file__).resolve().parents[1] / "benchmark" / "tonbo" / "gold.yaml"


def test_catalogue_has_at_least_100_unique_well_formed_fields():
    f = load_fields()
    names = [x["name"] for x in f]
    assert len(f) >= 100 and len(set(names)) == len(names)
    for x in f:
        assert x["aliases"] and (x.get("rhp_section") or x.get("sources")) and x.get("group")
        assert x.get("type", "number") in ("number", "text", "date")
    assert {x["group"] for x in f} >= {"financial", "issue", "risk"}
    # the headline financial fields the problem statement names
    for need in ("revenue_from_operations_fy26", "total_assets_fy26", "total_equity_fy26", "cash_and_bank_balances_fy26",
                 "long_term_borrowings_fy24", "short_term_borrowings_fy26", "restated_pat_fy26", "total_liabilities_fy26",
                 "net_cash_from_operating_activities_fy26", "finance_costs_fy26", "depreciation_and_amortisation_fy26"):
        assert need in names, need


def test_series_expands_one_field_per_period_and_rejects_duplicates(tmp_path):
    p = tmp_path / "f.yaml"
    p.write_text(yaml.safe_dump({"fields": [], "series": [{"name": "rev", "group": "financial", "type": "number", "unit": "INR_mn",
                 "periods": ["FY24", "FY25"], "rhp_section": "S", "aliases": ["revenue"]}]}), encoding="utf-8")
    f = load_fields(str(p))
    assert [(x["name"], x["period"]) for x in f] == [("rev_fy24", "FY24"), ("rev_fy25", "FY25")]
    p.write_text(yaml.safe_dump({"fields": [{"name": "rev_fy24", "aliases": ["a"], "rhp_section": "S"}],
                 "series": [{"name": "rev", "periods": ["FY24"], "aliases": ["a"], "rhp_section": "S"}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_fields(str(p))


def test_llm_description_carries_period_and_unit():
    d = describe({"aliases": ["revenue"], "period": "FY25", "unit": "INR_mn"})
    assert "FY25" in d and "INR_mn" in d


def test_negative_values_need_a_printed_loss_sign():
    assert citation_ok(D("-53.95"), "Income taxes paid (net) (49.61) (152.00) (53.95)")
    assert citation_ok(D("-1029.03"), "Cash generated  -1,029.03")
    assert not citation_ok(D("-53.95"), "Profit 53.95")          # unsigned digits do not verify a loss
    assert citation_ok(D("53.95"), "Profit 53.95")


def test_gold_reviewed_false_is_reported_separately_from_headline():
    gold = {"a": {"value": 1}, "b": {"value": 2, "reviewed": False}, "c": {"value": 3, "reviewed": False}}
    flds = [ExtractedField(name="a", value=D(1), status=V.VERIFIED), ExtractedField(name="b", value=D(2), status=V.VERIFIED),
            ExtractedField(name="c", value=D(9), status=V.VERIFIED)]
    r = M.extraction_accuracy(gold, flds)
    assert r.score == 100.0 and "1/1" in r.detail and "1/2 AI-labelled" in r.detail


def test_gold_labels_cover_the_new_fields_and_are_flagged_unreviewed():
    g = yaml.safe_load(GOLD.read_text(encoding="utf-8"))["fields"]
    new = {k: v for k, v in g.items() if v.get("labelled_by")}
    assert len(new) >= 150 and all(v["reviewed"] is False for v in new.values())
    assert set(new) <= {x["name"] for x in load_fields()}


@pytest.fixture(scope="module")
def tonbo():
    if not RHP.exists():
        pytest.skip("Red-Herring-Prospectus.pdf not present at the repository root")
    from app.pipeline import Case
    c = Case("tonbo-cat", "mainboard", Path(tempfile.mkdtemp(prefix="cat_")))
    c.registry.register(RHP, "rhp", "issuer")
    return {f.name: f for f in c.extract()}


def test_real_rhp_every_labelled_field_matches_gold_and_nils_are_never_zero(tonbo):
    g = yaml.safe_load(GOLD.read_text(encoding="utf-8"))["fields"]
    res = M.extraction_accuracy({k: v for k, v in g.items() if v.get("labelled_by")}, list(tonbo.values()))
    bad = [r for r in res.rows if not r["match"]]
    assert not bad, bad[:5]
    nil = [k for k, v in g.items() if v.get("labelled_by") and v["value"] is None]
    assert nil and all(tonbo[k].status == V.MISSING and tonbo[k].value is None for k in nil)


def test_real_rhp_values_are_cited_on_the_pages_gold_names(tonbo):
    g = yaml.safe_load(GOLD.read_text(encoding="utf-8"))["fields"]
    off = [k for k, v in g.items() if v.get("labelled_by") and v["value"] is not None and tonbo[k].page != v["page"]]
    assert not off, off[:5]
    assert all(f.status == V.VERIFIED for k, f in tonbo.items() if g.get(k, {}).get("labelled_by") and f.value is not None)


def test_real_rhp_accounting_identities_hold(tonbo):
    """Non-circular: the extracted figures must satisfy the statements' own arithmetic (to rounding of 0.02)."""
    v = lambda n: tonbo[n].value or D(0)
    tol = D("0.02")
    for y in ("fy24", "fy25", "fy26"):
        assert abs(v(f"total_assets_{y}") - v(f"total_equity_and_liabilities_{y}")) <= tol
        assert abs(v(f"total_non_current_assets_{y}") + v(f"total_current_assets_{y}") - v(f"total_assets_{y}")) <= tol
        assert abs(v(f"total_equity_{y}") + v(f"total_liabilities_{y}") - v(f"total_equity_and_liabilities_{y}")) <= tol
        assert abs(v(f"total_non_current_liabilities_{y}") + v(f"total_current_liabilities_{y}") - v(f"total_liabilities_{y}")) <= tol
        assert abs(v(f"revenue_from_operations_{y}") + v(f"other_income_{y}") - v(f"total_income_{y}")) <= tol
        assert abs(v(f"total_income_{y}") - v(f"total_expenses_{y}") - v(f"profit_before_exceptional_items_and_tax_{y}")) <= tol
        assert abs(v(f"restated_pat_{y}") + v(f"total_other_comprehensive_income_{y}") - v(f"total_comprehensive_income_{y}")) <= tol
        assert abs(v(f"net_cash_from_operating_activities_{y}") + v(f"net_cash_from_investing_activities_{y}")
                   + v(f"net_cash_from_financing_activities_{y}") - v(f"net_increase_in_cash_and_equivalents_{y}")) <= tol
        assert abs(v(f"cash_equivalents_at_beginning_{y}") + v(f"net_increase_in_cash_and_equivalents_{y}")
                   - v(f"cash_equivalents_at_end_{y}")) <= tol
