# Tonbo multi-document benchmark (7 documents)

Run: 2026-12-12, existing pipeline **unmodified** (no extraction rule, parser or application code changed before or after the run; no Tonbo values in code). Mode: deterministic, no LLM.
Reproduce: `python <scripts>/run_multidoc.py` from `ipo_copilot/` (script kept outside the repo; it only calls the app). Raw rows: `results.json`. Gold: `gold_multidoc.yaml`.

## Headline
* **The pipeline extracts only from the RHP.** `Case.extract` reads the first `rhp` document and nothing else (`app/pipeline.py:61`). Registering the other documents changes no output: run B (all documents) is **identical to run A (RHP only)** field-for-field (identical).
* **4 of 7 documents cannot even be registered**: the registry has no doc type for the Prospectus, Basis for Offer Price, Basis of Allotment or Post-Offer Report (`unknown doc_type`). Registered: RHP (`rhp`), Price Band Advertisement (`price_band_ad`), Anchor notice (`anchor_letter`). Nothing was skipped silently; all 7 were opened and parsed.
* So multi-document completeness equals RHP-only completeness for everything the RHP supplies, and is **0 of 12** for everything that needs another document.

## Documents
| key | file | parse | pages | intended doc_type | registry accepts |
|---|---|---|---|---|---|
| rhp | Red-Herring-Prospectus.p | parsed | 554 | rhp | yes |
| price_band | 1ACACE31-A0DB-415D-B763- | parsed | 6 | price_band_ad | yes |
| prospectus | C3A40216-1DD8-4FA4-8BEB- | parsed | 553 | — (no such doc_type) | NO |
| bofp | D5EBD906-1876-4CA7-A42D- | parsed | 14 | — (no such doc_type) | NO |
| allotment | 55F3FDCC-7B72-4954-B824- | parsed | 3 | — (no such doc_type) | NO |
| anchor | 20261014-45.pdf | parsed | 2 | anchor_letter | yes |
| postoffer | 6200.pdf | parsed | 3 | — (no such doc_type) | NO |

All seven files exist and have extractable text (no OCR needed). Mapping of the unnamed files was made by reading their first page (Price Band Ad, Basis of Allotment, anchor notice, Post-Offer Report, Basis for Offer Price, Prospectus).

## Results (field level)
Run A = RHP only (before). Run B = all 7 documents offered to the pipeline (after). NOT_APPLICABLE is never counted as a failure; "Absent in source" = the RHP cell is a nil dash and the gold expects it to stay missing; both count as satisfied in completeness.

| Scope | Correct | Incorrect | Missing | NOT_APPLICABLE | Absent in source | Total | Completeness |
|---|---|---|---|---|---|---|---|
| A  RHP-only scope — all | 198 | 0 | 0 | 1 | 6 | 205 | 100.0% |
| A  RHP-only scope — human-reviewed gold | 5 | 0 | 0 | 1 | 0 | 6 | 100.0% |
| A  RHP-only scope — AI-labelled gold (not yet human-reviewed) | 193 | 0 | 0 | 0 | 6 | 199 | 100.0% |
| B  RHP-extractable scope (same fields, full set) | 198 | 0 | 0 | 1 | 6 | 205 | 100.0% |
| B  external-document-required catalogue fields | 0 | 0 | 2 | 0 | 0 | 2 | 0.0% |
| B  external facts with no catalogue field | 0 | 0 | 10 | 0 | 0 | 10 | 0.0% |
| B  **multi-document-only** (the two lines above) | 0 | 0 | 12 | 0 | 0 | 12 | 0.0% |
| B  everything (RHP + external) | 198 | 0 | 12 | 1 | 6 | 217 | 94.5% |

* **RHP-only completeness: 100.0%** (198 correct + 1 NOT_APPLICABLE + 6 absent-in-source of 205; 0 incorrect). Page citations exact for 198/198 correct values.
* **Multi-document completeness: 94.5% over all 217 gold items, but only 0/12 (0%) over the items that need another document** — the 94.5% is just the RHP block diluted by 205 items.
* Before/after: no change (A == B). The earlier headline "8/8 + 199/199" counted the two price-band fields as *correct because expected missing*; here they are re-classed as external-required, which is why they now show as missing rather than passed.

### Fields that remain missing (all 12) and why
| field | expected (document, page) | why still missing |
|---|---|---|
| price_band_lower | 665 (price_band p1, prospectus p11) | RHP prints `[●]`; the only extractor reads the RHP, not the ad |
| price_band_upper | 700 (price_band p1, prospectus p9) | same |
| offer_price | 700 (prospectus p155, postoffer p2) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |
| anchor_allocation_price | 700 (anchor p2, prospectus p7) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |
| anchor_shares_allocated | 3648013 (anchor p2, allotment p3, prospectus p8) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |
| anchor_investor_count | 25 (allotment p3) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |
| bid_offer_open_date | October 15, 2026 (price_band p6) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |
| bid_offer_close_date | October 19, 2026 (price_band p6) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |
| listing_date | October 23, 2026 (allotment p3, postoffer p2) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |
| offer_size_inr_mn | 8520.92 (postoffer p1, prospectus p138) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |
| subscription_times | 94.92 (postoffer p1) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |
| qib_holding_on_allotment_pct | 20.18 (postoffer p1) | no field in `config/mandatory_fields.yaml`, and no code reads that document type |

`fresh_issue_size` expects NOT_APPLICABLE (pure Offer for Sale; Post-Offer Report p1, Prospectus p138) and the pipeline reports NOT_APPLICABLE (RHP p141). Absent-in-source fields: exceptional_items_fy26, mat_credit_fy25, mat_credit_fy26, capital_work_in_progress_fy24, long_term_borrowings_fy25, long_term_borrowings_fy26. `public_shareholding_post_issue` is unlabelled/not scored: 48,939,500 is not in the RHP or the Prospectus.

## Gold evidence (machine-checked: the string occurs on the stated page of that file)
| field | document | PDF page | text searched | found |
|---|---|---|---|---|
| price_band_lower | price_band | 1 | `Floor Price of `665.00` | yes |
| price_band_lower | prospectus | 11 | `being ₹665 per Equity Share` | yes |
| price_band_upper | price_band | 1 | `Cap Price of `700.00` | yes |
| price_band_upper | prospectus | 9 | `higher end of the Price Band, i.e. ₹700` | yes |
| fresh_issue_size | postoffer | 1 | `The IPO was a pure OFS` | yes |
| fresh_issue_size | prospectus | 138 | `Offer for Sale of 12,174,046` | yes |
| offer_price | prospectus | 155 | `The Offer Price of ₹700.00` | yes |
| offer_price | postoffer | 2 | `700.00` | yes |
| anchor_allocation_price | anchor | 2 | `Rs.700/-` | yes |
| anchor_allocation_price | prospectus | 7 | `being ₹700.00 per Equity Share` | yes |
| anchor_shares_allocated | anchor | 2 | `36,48,013` | yes |
| anchor_shares_allocated | allotment | 3 | `3,648,013` | yes |
| anchor_shares_allocated | prospectus | 8 | `3,648,013` | yes |
| anchor_investor_count | allotment | 3 | `25 Anchor Investors` | yes |
| bid_offer_open_date | price_band | 6 | `Thursday, October 15, 2026` | yes |
| bid_offer_close_date | price_band | 6 | `Monday, October 19, 2026` | yes |
| listing_date | allotment | 3 | `October 23, 2026` | yes |
| listing_date | postoffer | 2 | `October 23, 2026` | yes |
| offer_size_inr_mn | postoffer | 1 | `8,520.92` | yes |
| offer_size_inr_mn | prospectus | 138 | `₹8,520.92 million` | yes |
| subscription_times | postoffer | 1 | `94.92` | yes |
| qib_holding_on_allotment_pct | postoffer | 1 | `20.18%` | yes |

All 22 checks: all found. RHP-extractable gold (205 fields) is `../tonbo/gold.yaml`; pages there were verified earlier and are matched exactly by the extractor.

## Probe C — the Prospectus pushed through the same extractor (not a supported mapping)
To see what the unchanged extractor does with a non-RHP offer document, the Prospectus was registered **as `rhp`** (a deliberate mislabel, for diagnosis only, not part of the headline). Against the RHP gold values it gets 195 correct / 0 incorrect / 3 missing of 205 (98.5%); price band still missing. Misses: `rhp_date` (the document is not an RHP; its date is October 19, 2026, so a mismatch with the RHP gold is expected), `offer_for_sale_shares` and `employee_reservation_shares` (the Prospectus prints `12,174,046#` and `14,000*#`; the patterns need the number followed directly by "Equity Shares"), `price_band_*` (Prospectus says "being ₹665", the pattern wants "is ₹"). Page numbers are not comparable (gold pages are RHP pages).

## Limitations
* Gold for the external documents and the 199 financial labels was read from document text by the AI assistant and is **not human-reviewed**; the 6 human-reviewed items are the original workbook labels.
* "Multi-document" gold covers only facts that were present and unambiguous; derived metrics, the policy checks and IC-note content were not part of this run (no policy document or sample working supplied).
* Source inconsistency: Post-Offer Report p1 cites the Prospectus as "dated October 19, 2025"; the Prospectus is dated October 19, 2026. Not corrected.
* Anchor notice writes the quantity in Indian grouping (36,48,013); matches 3,648,013 in the Prospectus and Basis of Allotment.
* Run time per full extraction ≈ 18.8 s; productivity not measured here.

## Recommended next fixes (not done, by instruction)
1. Add doc types `prospectus`, `basis_for_offer_price`, `basis_of_allotment`, `post_offer_report` to the registry (and `anchor_letter` / `price_band_ad` are already accepted but unused).
2. Make extraction source-aware: per field, list which doc types may supply it, and read price band from `price_band_ad`/`prospectus`, falling back to the RHP; keep a conflict between documents as a visible CONFLICT rather than a silent override (the conflict machinery exists).
3. Add catalogue fields for offer price, anchor allocation (shares, price, investors), bid/offer dates, listing date, offer size, subscription, QIB holding, each with document-specific patterns that tolerate footnote markers (`#`, `*`) and Indian digit grouping.
4. Have a person review the 199 AI-labelled RHP values and the external gold in `gold_multidoc.yaml`.
5. Fix the Prospectus-variant patterns (`being ₹`, trailing `#`/`*#` markers) once the Prospectus is a supported type.
