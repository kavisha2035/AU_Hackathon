# Tonbo multi-document benchmark — after implementing multi-document extraction

Run 2026-12-12. Same seven documents, same gold (`gold_multidoc.yaml`, **unchanged**), same scoring script as the baseline. Baseline results are kept in `report_baseline.md` / `results_baseline.json`. Raw rows: `results.json`.
Mode: deterministic, no LLM. AI-labelled gold (199 RHP financial labels and all external-document labels) is reported separately from human-reviewed gold.

## What changed in the application
* Registry accepts `prospectus`, `basis_for_offer_price`, `basis_of_allotment`, `post_offer_report` (plus the existing `price_band_ad`, `anchor_letter`).
* New `app/extract/multidoc.py` reads every registered document of a type a field lists under `sources:` and keeps one candidate per hit (document, page, value, excerpt, confidence). All candidates agree -> value from the highest-authority source, confidence 0.97 when two or more documents agree (0.80 single source); any disagreement -> status CONFLICT, no value, each candidate becomes an Observation in the existing reviewer conflict workflow (authority rank is only a hint). Resolving the conflict sets the field to the reviewer's choice, cited to that document and page, through the normal correction + audit path.
* 10 new generic catalogue fields (offer price, anchor price/shares/investors, bid open/close, listing date, offer size, subscription, QIB holding) and `sources:` for `price_band_lower/upper`. Patterns use macros `{num}` (Indian or Western grouping, optional decimals, trailing `*` `#` `*#` `†` marks), `{cur}`, `{date}`, `{wd}`; PDF ligatures are folded. No company names or values are in code or config.
* RHP extractor, its patterns and parsers are untouched.

## Documents
| key | file | parse | pages | doc type | registered |
|---|---|---|---|---|---|
| rhp | Red-Herring-Prospectus.pdf | parsed | 554 | rhp | yes |
| price_band | 1ACACE31-A0DB-415D-B763-B1 | parsed | 6 | price_band_ad | yes |
| prospectus | C3A40216-1DD8-4FA4-8BEB-C2 | parsed | 553 | - | yes |
| bofp | D5EBD906-1876-4CA7-A42D-23 | parsed | 14 | - | yes |
| allotment | 55F3FDCC-7B72-4954-B824-A3 | parsed | 3 | - | yes |
| anchor | 20261014-45.pdf | parsed | 2 | anchor_letter | yes |
| postoffer | 6200.pdf | parsed | 3 | - | yes |

All seven documents were registered under their own type and read. Nothing was refused or skipped (baseline: 4 refused).

## Results
A = RHP only. B = all seven documents. Baseline B (before) = identical to A.

| Scope | Correct | Incorrect | Missing | NOT_APPLICABLE | Absent in source | Total | Completeness |
|---|---|---|---|---|---|---|---|
| RHP-only completeness (A) — all | 198 | 0 | 0 | 1 | 6 | 205 | 100.0% |
| RHP-only — human-reviewed gold (A) | 5 | 0 | 0 | 1 | 0 | 6 | 100.0% |
| RHP-only — AI-labelled gold (A) | 193 | 0 | 0 | 0 | 6 | 199 | 100.0% |
| RHP-extractable scope in the full-set run (B) | 198 | 0 | 0 | 1 | 6 | 205 | 100.0% |
| External-document-required completeness — BEFORE (baseline B) | 0 | 0 | 12 | 0 | 0 | 12 | 0.0% |
| External-document-required completeness — AFTER (B) | 12 | 0 | 0 | 0 | 0 | 12 | 100.0% |
|    of which catalogue fields that needed another document (2) | 2 | 0 | 0 | 0 | 0 | 2 | 100.0% |
|    of which the ten new facts (10) | 10 | 0 | 0 | 0 | 0 | 10 | 100.0% |
| Overall completeness — BEFORE (baseline B, 217 items) | 198 | 0 | 12 | 1 | 6 | 217 | 94.5% |
| Overall completeness — AFTER (B, 217 items) | 210 | 0 | 0 | 1 | 6 | 217 | 100.0% |

* RHP-only: **100.0%** after, 100.0% before. 208/208 original field results (value, status, page) are byte-identical to the baseline RHP-only run; changed: none.
* Full set vs RHP-only differs in exactly 12 fields, all external-document fields (the 2 price-band fields plus the 10 new facts). None of the other 206 original RHP fields changed.
* **External-document-required: 12/12 correct, 0 incorrect, 0 missing** (before: 0/12).
* Remaining conflicts raised on the real documents: **0** (documents agree wherever more than one states a fact). Conflict handling is exercised by synthetic tests, not by this data.
* Remaining missing: none among the scored items. `public_shareholding_post_issue` is still unlabelled/unscored (48,939,500 is in no document); the 6 absent-in-source fields are nil cells in the RHP.

## Field-level evidence (run B)
| field | gold | extracted | outcome | cited | confidence | cited page is one the gold lists? | all candidates (document page) |
|---|---|---|---|---|---|---|---|
| price_band_upper | 700 | 700 | correct | prospectus-001 p9 | 0.97 | yes | prospectus-001 p9; prospectus-001 p143; basis_for_offer_price-001 p2; price_band_ad-001 p1; price_band_ad-001 p5 |
| price_band_lower | 665 | 665 | correct | prospectus-001 p11 | 0.97 | yes | prospectus-001 p11; prospectus-001 p143; basis_for_offer_price-001 p2; price_band_ad-001 p1; price_band_ad-001 p5 |
| offer_price | 700 | 700 | correct | prospectus-001 p9 | 0.97 | no (value is on the cited page; gold lists p155) | prospectus-001 p9; prospectus-001 p155; post_offer_report-001 p2 |
| anchor_allocation_price | 700 | 700.00 | correct | prospectus-001 p7 | 0.97 | yes | prospectus-001 p7; basis_of_allotment-001 p3; anchor_letter-001 p2 |
| anchor_shares_allocated | 3648013 | 3648013 | correct | prospectus-001 p8 | 0.97 | yes | prospectus-001 p8; basis_of_allotment-001 p3; anchor_letter-001 p2 |
| anchor_investor_count | 25 | 25 | correct | basis_of_allotment-001 p3 | 0.8 | yes | basis_of_allotment-001 p3 |
| bid_offer_open_date | October 15, 2026 | 2026-10-15 | correct | prospectus-001 p2 | 0.97 | no (value is on the cited page; gold lists p6) | prospectus-001 p2; prospectus-001 p3; prospectus-001 p477; price_band_ad-001 p6 |
| bid_offer_close_date | October 19, 2026 | 2026-10-19 | correct | prospectus-001 p2 | 0.97 | no (value is on the cited page; gold lists p6) | prospectus-001 p2; prospectus-001 p3; prospectus-001 p477; price_band_ad-001 p6 |
| listing_date | October 23, 2026 | 2026-10-23 | correct | basis_of_allotment-001 p1 | 0.97 | no (value is on the cited page; gold lists p3) | basis_of_allotment-001 p1; basis_of_allotment-001 p3; post_offer_report-001 p2 |
| offer_size_inr_mn | 8520.92 | 8520.92 | correct | prospectus-001 p110 | 0.97 | no (value is on the cited page; gold lists p1) | prospectus-001 p110; prospectus-001 p138; post_offer_report-001 p1 |
| subscription_times | 94.92 | 94.92 | correct | post_offer_report-001 p1 | 0.8 | yes | post_offer_report-001 p1 |
| qib_holding_on_allotment_pct | 20.18 | 20.18 | correct | post_offer_report-001 p1 | 0.8 | yes | post_offer_report-001 p1 |

Dates are stored as ISO and compared as dates with the gold's prose date. Every cited value was re-found on its cited page by the extractor (`citation_ok`); where the cited page is not the page the gold lists, the value is correct and verified on the cited page (the gold lists one source page per document, not every page that states the fact). Gold values were not edited.

## Limitations
* **The patterns were written while looking at this document set** (there is no held-out issuer). 12/12 here demonstrates they work on these seven documents, not that they generalise; formatting variants are covered by synthetic tests only. A second issuer's documents would be the real test.
* External gold and the 199 RHP financial labels are AI-labelled and not human-reviewed.
* Documents are read deterministically (no LLM); a layout the patterns do not match yields MISSING, never a guessed value.
* Real-data conflict behaviour was not triggered (no disagreement exists in this pack); it is covered by synthetic tests.
* Source inconsistency noted, not corrected: the Post-Offer Report footnote dates the Prospectus October 19, 2025 (it is 2026).
* Extraction time: A 25.3 s, B 28.3 s.

## Recommended next fixes
1. Run a second issuer's pack (different layout) before trusting the patterns; add patterns, not special cases.
2. Prefer, per field, the page of the defining sentence; today the first page in page order wins among agreeing candidates of the same document.
3. Let a human review the AI-labelled gold, then lock it.
4. Add Prospectus patterns for the remaining RHP-only fields that the Prospectus restates, with RHP-vs-Prospectus conflict detection.
