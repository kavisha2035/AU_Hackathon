"""Multi-document extraction: new doc types, per-document parsers, source-aware merge, conflicts, formatting variants.
Synthetic documents only (generic company 'Acme Ltd', invented numbers); real-document results live in the benchmark."""
from decimal import Decimal
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from app import store
from app.api import main
from app.extract import multidoc as M
from app.extract.extractor import load_fields
from app.ingest.registry import DOC_TYPES, Registry
from app.pipeline import Case

DEV = lambda role, u="u": {"X-User": u, "X-Role": role}


def pdf(path, pages, toc=None):
    d = fitz.open()
    for t in pages:
        d.new_page().insert_text((40, 60), t, fontsize=7)
    if toc:
        d.set_toc(toc)
    d.save(str(path)); return path


def rhp(tmp):
    return pdf(tmp / "rhp.pdf", ["Basic Terms of the Offer lower end of the Price Band is Rs. [●] higher end of the Price Band is Rs. [●]", "Capital Structure"],
               [[1, "Basic Terms of the Offer", 1], [1, "Capital Structure", 2]])


def case_with(tmp, **docs):
    c = Case("t", "mainboard", tmp / "case"); c.registry.register(rhp(tmp), "rhp", "i")
    for t, text in docs.items():
        c.registry.register(pdf(tmp / f"{t}.pdf", text if isinstance(text, list) else [text]), t, "x")
    return c


def F(c, name): return next(f for f in c.fields if f.name == name)


# ---- document types ------------------------------------------------------------------------------
def test_all_required_document_types_are_registrable():
    assert {"prospectus", "basis_for_offer_price", "basis_of_allotment", "post_offer_report", "price_band_ad", "anchor_letter"} <= DOC_TYPES


def test_every_source_doc_type_in_the_catalogue_is_a_known_registrable_type():
    for s in load_fields():
        for t in s.get("sources", {}):
            assert t in DOC_TYPES and t in M.EXTERNAL_TYPES, (s["name"], t)


def test_the_ten_facts_are_in_the_catalogue_and_patterns_compile():
    names = {s["name"]: s for s in load_fields()}
    for n in ("offer_price", "anchor_price", "anchor_shares", "anchor_investors", "bid_open_date", "bid_close_date", "listing_date",
              "offer_size_inr_mn", "subscription_times", "qib_holding_on_allotment_pct"):
        assert n in names and names[n]["sources"], n
        for pats in names[n]["sources"].values():
            for p in pats:
                import re; re.compile(M.expand(p))


# ---- formatting variants ---------------------------------------------------------------------------
@pytest.mark.parametrize("text,exp", [("36,48,013", 3648013), ("3,648,013", 3648013), ("3648013", 3648013), ("12,174,046#", 12174046),
                                      ("14,000*#", 14000), ("8,520.92*#", Decimal("8520.92")), ("1,23,45,678.50", Decimal("12345678.50"))])
def test_numbers_with_indian_grouping_and_footnote_marks(text, exp):
    spec = {"name": "x", "type": "number", "sources": {"prospectus": ["Quantity {num} units"]}}
    h = M.hits(spec, "prospectus", {4: M.normalise_text(f"Quantity {text} units")})
    assert [x["value"] for x in h] == [Decimal(exp)] and h[0]["page"] == 4 and h[0]["cited"]


def test_marker_directly_after_number_does_not_swallow_following_text():
    spec = {"name": "x", "type": "number", "sources": {"prospectus": ["of {num} Equity Shares"]}}
    assert M.hits(spec, "prospectus", {1: "of 14,000*# Equity Shares"})[0]["value"] == 14000


@pytest.mark.parametrize("raw,iso", [("October 15, 2026", "2026-10-15"), ("15th October 2026", "2026-10-15"), ("15 October, 2026", "2026-10-15"),
                                     ("Oct 15, 2026", None), ("February 30, 2026", None), ("garbage", None)])
def test_date_parsing(raw, iso):
    d = M.parse_date(raw); assert (d.isoformat() if d else None) == iso


def test_ligatures_and_glyph_currency_are_normalised():
    assert "fi" in M.normalise_text("ﬁnalised") and "ff" in M.normalise_text("Oﬀ er")
    spec = {"name": "x", "type": "number", "sources": {"price_band_ad": ["Floor Price of {cur}{num}"]}}
    for cur in ("₹", "Rs.", "INR ", "`"):
        assert M.hits(spec, "price_band_ad", {1: f"Floor Price of {cur}665.00"})[0]["value"] == 665


def test_placeholders_are_never_values():
    spec = {"name": "x", "type": "number", "sources": {"prospectus": ["Offer Price {cur}(\\[●\\]|[\\d,]+)"]}}
    assert M.hits(spec, "prospectus", {1: "Offer Price Rs. [●]"}) == []


# ---- extraction through the pipeline ---------------------------------------------------------------
BAND = "Floor Price of `665.00 per Equity Share Cap Price of `700.00 per Equity Share"


def test_rhp_only_results_are_unchanged_by_the_new_machinery(tmp_path):
    c = Case("t", "mainboard", tmp_path / "c"); c.registry.register(rhp(tmp_path), "rhp", "i"); c.extract(None)
    for n in ("price_band_lower", "price_band_upper"):
        assert F(c, n).status.value == "missing" and F(c, n).value is None
    new = {"offer_price", "anchor_price", "anchor_shares", "anchor_investors", "bid_open_date", "bid_close_date", "listing_date",
           "offer_size_inr_mn", "subscription_times", "qib_holding_on_allotment_pct"}
    assert all(F(c, n).status.value == "missing" for n in new) and c.conflicts == []


def test_price_band_ad_is_actually_parsed_with_citation(tmp_path):
    c = case_with(tmp_path, price_band_ad=BAND); c.extract(None)
    lo, hi = F(c, "price_band_lower"), F(c, "price_band_upper")
    assert (lo.value, hi.value) == (665, 700) and lo.doc_id == hi.doc_id == "price_band_ad-001" and lo.page == hi.page == 1
    assert lo.status.value == "verified" and lo.confidence == 0.80 and lo.candidates[0]["doc_type"] == "price_band_ad"


def test_agreeing_documents_raise_confidence_and_keep_every_citation(tmp_path):
    c = case_with(tmp_path, price_band_ad=BAND, prospectus="Floor Price The lower end of the Price Band, being Rs.665 per Equity Share "
                  "Cap Price The higher end of the Price Band, i.e. Rs.700 per Equity Share")
    c.extract(None); hi = F(c, "price_band_upper")
    assert hi.value == 700 and hi.status.value == "verified" and hi.confidence == 0.97
    assert {x["doc_id"] for x in hi.candidates} == {"price_band_ad-001", "prospectus-001"} and hi.doc_id == "prospectus-001"   # highest authority
    assert c.conflicts == []                                    # agreement is not a conflict


def test_disagreeing_documents_make_a_reviewable_conflict_and_never_pick_one(tmp_path):
    c = case_with(tmp_path, price_band_ad=BAND, prospectus="Floor Price The lower end of the Price Band, being Rs.665 per Equity Share "
                  "Cap Price The higher end of the Price Band, i.e. Rs.710 per Equity Share")
    c.extract(None); hi, lo = F(c, "price_band_upper"), F(c, "price_band_lower")
    assert hi.status.value == "conflict" and hi.value is None and hi.doc_id is None and "documents disagree" in hi.excerpt
    assert lo.status.value == "verified" and lo.value == 665                                 # the agreeing bound is unaffected
    k = next(k for k in c.conflicts if k.field == "price_band_upper")
    assert not k.resolved and {(o.source_type, str(o.value)) for o in k.observations} == {("price_band_ad", "700.00"), ("prospectus", "710")}
    assert k.suggested.source_type == "prospectus"                                         # a hint only
    assert any(r["category"] == "conflicting_value" and r["item"] == "price_band_upper" and r["severity"] == "high" for r in c.exceptions())
    assert not any(r["category"] == "extraction_mismatch" and r["item"] == "price_band_upper" for r in c.exceptions())   # reported once


def test_rhp_value_that_differs_from_a_later_document_is_a_conflict_not_an_override():
    from app.core.models import ExtractedField, ValidationStatus as V
    base = ExtractedField(name="z", value=Decimal(650), status=V.VERIFIED, doc_id="rhp-001", page=3, confidence=0.8, excerpt="x")
    cands = [dict(doc_id="rhp-001", doc_type="rhp", page=3, value=Decimal(650), excerpt="x", cited=True),
             dict(doc_id="a-1", doc_type="price_band_ad", page=1, value=Decimal(700), excerpt="y", cited=True)]
    f = M.combine({"name": "z"}, base, cands, [])
    assert f.status == V.CONFLICT and f.value is None and {x["doc_id"] for x in f.candidates} == {"rhp-001", "a-1"}


def test_conflicting_values_inside_one_document_are_also_surfaced(tmp_path):
    c = case_with(tmp_path, price_band_ad=[BAND, "Floor Price of `600.00 per Equity Share"]); c.extract(None)
    assert F(c, "price_band_lower").status.value == "conflict"


def test_non_catalogue_types_are_not_read(tmp_path):
    c = case_with(tmp_path, policy_extract="Offer Price of Rs.999 has been determined"); c.extract(None)
    assert F(c, "offer_price").status.value == "missing"


def test_rhp_not_applicable_is_never_overridden(tmp_path):
    specs = [{"name": "z", "type": "number", "sources": {"prospectus": ["Z {num}"]}}]
    from app.core.models import ExtractedField, ValidationStatus as V
    base = ExtractedField(name="z", status=V.NOT_APPLICABLE, page=3, doc_id="rhp-001")
    assert M.combine(specs[0], base, [dict(doc_id="p-1", doc_type="prospectus", page=1, value=Decimal(5), excerpt="", cited=True)], []).status == V.NOT_APPLICABLE


def test_uncited_value_is_low_confidence():
    f = M.combine({"name": "z"}, None, [dict(doc_id="p-1", doc_type="prospectus", page=1, value=Decimal(5), excerpt="x", cited=False)], [])
    assert f.status.value == "low_confidence" and f.confidence == 0.40


# ---- reviewer workflow over the API ----------------------------------------------------------------
@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "data" / "cases"); main.CASES.clear(); (tmp_path / "data" / "cases").mkdir(parents=True)
    return TestClient(main.app), tmp_path


def up(c, cid, path, doc_type):
    r = c.post(f"/cases/{cid}/documents", data={"doc_type": doc_type, "source_owner": "x"}, files={"file": (path.name, path.read_bytes())}, headers=DEV("analyst"))
    assert r.status_code == 200, r.text


def test_api_new_doc_types_accepted_and_conflict_resolution_sets_the_field_with_citation(api):
    c, tmp = api; c.post("/cases?case_id=m1", headers=DEV("analyst"))
    up(c, "m1", rhp(tmp), "rhp"); up(c, "m1", pdf(tmp / "ad.pdf", [BAND]), "price_band_ad")
    up(c, "m1", pdf(tmp / "pr.pdf", ["Cap Price The higher end of the Price Band, i.e. Rs.710 per Equity Share"]), "prospectus")
    for t in ("basis_for_offer_price", "basis_of_allotment", "post_offer_report"):
        up(c, "m1", pdf(tmp / f"{t}.pdf", ["x"]), t)
    assert c.post("/cases/m1/extract", headers=DEV("analyst")).status_code == 200
    ks = {k["field"]: k for k in c.get("/cases/m1/conflicts", headers=DEV("reviewer")).json()}
    assert set(ks) == {"price_band_upper"} and not ks["price_band_upper"]["resolved"]
    assert c.post("/cases/m1/conflicts/price_band_upper/resolve", json={"chosen_index": 0, "rationale": "x"}, headers=DEV("analyst")).status_code == 403
    obs = ks["price_band_upper"]["observations"]; idx = next(i for i, o in enumerate(obs) if o["source_type"] == "prospectus")
    assert c.post("/cases/m1/conflicts/price_band_upper/resolve", json={"chosen_index": idx, "rationale": "Prospectus is final"}, headers=DEV("reviewer", "rev")).status_code == 200
    f = {x["name"]: x for x in c.get("/cases/m1/fields", headers=DEV("reviewer")).json()}["price_band_upper"]
    assert f["status"] == "corrected" and Decimal(str(f["value"])) == 710 and f["doc_id"] == "prospectus-001" and f["page"] == 1
    assert any(e["action"] == "correct" and "conflict resolved" in (e.get("reason") or e.get("rationale") or "") for e in c.get("/cases/m1/audit", headers=DEV("reviewer")).json())


def test_manual_observation_update_keeps_document_conflicts_open_and_resolutions(api):
    c, tmp = api; c.post("/cases?case_id=m2", headers=DEV("analyst"))
    up(c, "m2", rhp(tmp), "rhp"); up(c, "m2", pdf(tmp / "ad.pdf", [BAND]), "price_band_ad")
    up(c, "m2", pdf(tmp / "pr.pdf", ["Cap Price The higher end of the Price Band, i.e. Rs.710 per Equity Share"]), "prospectus")
    c.post("/cases/m2/extract", headers=DEV("analyst"))
    r = c.put("/cases/m2/observations", json=[{"field": "x", "value": "1", "source_type": "rhp", "doc_id": "rhp-001"},
                                              {"field": "x", "value": "2", "source_type": "prospectus", "doc_id": "prospectus-001"}], headers=DEV("reviewer"))
    assert r.json()["conflicts"] == 2 and not any("removed" in n for n in r.json()["notes"])
    c.post("/cases/m2/conflicts/price_band_upper/resolve", json={"chosen_index": 0, "rationale": "r"}, headers=DEV("reviewer"))
    r = c.put("/cases/m2/observations", json=[], headers=DEV("reviewer"))
    ks = {k["field"]: k for k in c.get("/cases/m2/conflicts", headers=DEV("reviewer")).json()}
    assert set(ks) == {"price_band_upper"} and ks["price_band_upper"]["resolved"]


def test_cross_document_state_survives_a_restart(api):
    c, tmp = api; c.post("/cases?case_id=m3", headers=DEV("analyst"))
    up(c, "m3", rhp(tmp), "rhp"); up(c, "m3", pdf(tmp / "ad.pdf", [BAND]), "price_band_ad")
    up(c, "m3", pdf(tmp / "pr.pdf", ["Cap Price The higher end of the Price Band, i.e. Rs.710 per Equity Share"]), "prospectus")
    c.post("/cases/m3/extract", headers=DEV("analyst"))
    main.CASES.clear(); main.CASES.update(store.load_all(main.DATA))
    k = main.CASES["m3"]
    assert [x.field for x in k.conflicts] == ["price_band_upper"] and len(k.doc_observations) == 2
    assert next(f for f in k.fields if f.name == "price_band_upper").status.value == "conflict"
