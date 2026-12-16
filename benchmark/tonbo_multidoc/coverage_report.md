# Mandatory-field coverage — Tonbo, 7 documents

Run 2026-12-12. Reproduce: `python -m app.benchmark.coverage benchmark/tonbo_multidoc/spec.yaml --out <dir>` (and `spec_rhp_only.yaml`). Field-level detail with document and page for every field: `coverage_full/coverage.md` (all seven documents) and `coverage_rhp_only/coverage.md`; raw data in the matching `coverage.json`. The concept-to-field mapping is `config/field_coverage.yaml`.

## What "mandatory" means here
The problem statement (Task 2) names categories, not fields: *issuer, issue, financial, valuation, market, risk, objects-of-issue and anchor fields, including issuer and issue details, restated financials and ratios, valuation multiples and anchor allocation data*. There is no itemised list, so each concept in the manifest is derived from those categories and from what the IPO Working and IC note use. No field was added without a printed source in the offer documents, and no value is typed in anywhere.

## Result
Catalogue: **208 -> 274 fields** (+10 post-pricing facts from the previous step, +56 in this step). Columns are Extracted / MISSING / NOT_APPLICABLE; MISSING and NOT_APPLICABLE are separate and NOT_APPLICABLE is not a gap.

| Category | Fields before | Fields now | RHP only (E / M / NA) | All 7 documents (E / M / NA) | Concepts not implemented |
|---|---|---|---|---|---|
| issuer | 3 | 11 | 11 / 0 / 0 | 11 / 0 / 0 | 4 |
| issue | 15 | 30 | 12 / 17 / 1 | 28 / 1 / 1 | 2 |
| financial | 189 | 201 | 195 / 6 / 0 | 195 / 6 / 0 | 3 |
| valuation | 0 | 10 | 0 / 10 / 0 | 10 / 0 / 0 | 2 |
| market | 0 | 2 | 2 / 0 / 0 | 2 / 0 / 0 | 2 |
| risk | 1 | 6 | 6 / 0 / 0 | 6 / 0 / 0 | 3 |
| objects_of_issue | 0 | 2 | 0 / 1 / 1 | 1 / 0 / 1 | 1 |
| anchor | 0 | 12 | 1 / 11 / 0 | 12 / 0 / 0 | 2 |
| **total** | 208 | 274 | 227 / 45 / 2 | 265 / 7 / 2 | 19 |

("Fields before" = the 208-field catalogue before the post-pricing facts were added. Conflicts: 0. Low-confidence: 0.)

The original 208 fields, RHP only: **no result changed** (value, status and page identical to the baseline run). The seven-document gold benchmark is unchanged: 198 correct + 1 NOT_APPLICABLE + 6 absent-in-source of 205 RHP items, and 12/12 external items.

## Fields that are MISSING or NOT_APPLICABLE with all seven documents
| Field | Status | Why |
|---|---|---|
| public_shareholding_post_issue | MISSING | no document states it as one figure (checked the RHP and the Prospectus) |
| exceptional_items_fy26 | MISSING | nil cell (-) in the restated statement; no value is printed |
| mat_credit_fy25 | MISSING | nil cell (-) in the restated statement; no value is printed |
| mat_credit_fy26 | MISSING | nil cell (-) in the restated statement; no value is printed |
| capital_work_in_progress_fy24 | MISSING | nil cell (-) in the restated statement; no value is printed |
| long_term_borrowings_fy25 | MISSING | nil cell (-) in the restated statement; no value is printed |
| long_term_borrowings_fy26 | MISSING | nil cell (-) in the restated statement; no value is printed |
| fresh_issue_size | NOT_APPLICABLE | the offer documents state this is an Offer for Sale: the company receives no proceeds and there is no fresh issue |
| proceeds_to_company_inr_mn | NOT_APPLICABLE | the offer documents state this is an Offer for Sale: the company receives no proceeds and there is no fresh issue |

With the RHP alone, the 39 non-financial MISSING fields are the facts printed only after pricing (price band, offer price, lot size, offer-structure portions, offer size, multiples, anchor data, bid and listing dates); several appear as `[●]` in the RHP and are reported MISSING, never as a value.

## Concepts with no catalogue field (not implemented, with reason)
| Category | Concept | Reason |
|---|---|---|
| issuer | Book running lead managers | Several entities with contact blocks in one table; no single-value pattern that is safe across layouts, so none was added. |
| issuer | Directors and key managerial personnel | Narrative/tabular section with variable structure; not extracted. Reviewer or narrative step. |
| issuer | Industry / business description | Narrative sections (Our Business, Industry Overview); not a field. Drafted by the narrative step from public RHP text or left to the reviewer. |
| issuer | Subsidiaries and group companies | Names only appear in running text/definitions; no reliable pattern, so none was added. |
| issue | Selling shareholders and their offered shares | Multi-row table with names; not extracted (the offer-for-sale total is). |
| issue | Minimum application amount | Derived (lot size x price); calculated, not extracted. |
| financial | Margins | Calculated deterministically by the calculation engine (pat_margin, revenue_growth, roe, roce, debt_to_equity, ...) from the extracted lines above; they are metrics, not extracted fields. |
| financial | Company-reported KPI table (gross profit | Header cells carry the date inside the cell text ('For the period ended March 31, 2026#') and the serial-number column looks like data, so the period-aware row reader abstains; reading it by fixed column position would be a guess about column order. Not implemented. |
| financial | Accounting ratios note (Note 54) | Table extracts as interleaved text with no recoverable row/column structure; not implemented. |
| valuation | P/B | Calculated by the calculation engine from price and extracted statements; not extracted fields. |
| valuation | Peer-by-peer comparison table | Per-peer rows (revenue, EPS, P/E, RoNW, NAV) with company names are not extracted; only the summary statistics are. |
| market | NSE/BSE issue information and post-anchor parameters (date- and time-stamped) | Needs market_snapshot documents. None was supplied and the layout of the exchange pages is unknown, so no parser or fields were invented; stale-data checking exists for snapshot documents. |
| market | Post-listing prices and index data | The Post-Offer Report prints NA for these; there is nothing to extract for this issue. |
| risk | Litigation against directors | Only the company-level row of the summary table is read; the other rows are not extracted. |
| risk | Risk factor text and ranking | Narrative; belongs to the reviewer / narrative step, not to a numeric or fact field. |
| risk | Auditor qualifications and emphasis of matter | Free text inside the auditor's report; not extracted. |
| objects_of_issue | Utilisation of fresh-issue proceeds | Reported through fresh_issue_size and proceeds_to_company_inr_mn: for an offer for sale both are NOT_APPLICABLE per the document. For an issue with a fresh component the object-wise schedule is a table that is not extracted. |
| anchor | Investor-level anchor allocation (names | Comes from the anchor allocation file. Only the exchange notice (totals) was supplied, so no investor list exists to parse. The calculation engine takes such a list when entered. |
| anchor | Allocation categories after the fifth column | The Basis of Allotment text layer has nine values under ten headings, so columns after the fifth cannot be assigned by position; only the row total is read. |

## Evidence and accuracy
* Every extracted value of the 65 newly added fields that was extracted was re-checked against the page it cites: 65/65 found on their cited page. Exceptions: none.
* **Accuracy against a hand-labelled gold set is NOT MEASURED for these 56 fields** (none exists). I read each extracted value against its source text and found them consistent, but that is a review by the same assistant that wrote the patterns, not independent labelling. The anchor category row also cross-checks: the five category cells sum to the row total (3,648,013).
* Where more than one document states a fact they agree (confidence 0.97); no conflicts arose on this pack.

## Limitations
* **Patterns were written while reading these seven documents.** No second issuer was available, so generalisation is untested; formats such as Indian digit grouping, `*`/`#`/`*#` marks, ligatures and several rupee glyphs are covered by synthetic tests, not by another real document.
* `listing_exchanges` assumes the second exchange is abbreviated NSE in the sentence; other wording yields MISSING rather than a guess.
* Anchor allocation by category reads only the first five columns plus the row total, because this table's text layer has nine values under ten headings.
* Market-information snapshots (NSE/BSE issue information, post-anchor parameters) have no document in the pack and no parser; this is the one category-level gap that needs new input.
* The company-reported KPI table and Note 54 ratios are not read (reasons above); margins, growth, ROE, ROCE etc. remain calculated by the calculation engine from the extracted lines.
* Litigation counts are read for the company row only and "Nil" is stored as a stated zero.

## Other changes made while doing this
* Text-row reader: a footnote mark on a header cell (`2026*`) no longer hides a part-year column, and when a header label mentions both a part-year and a March-31 cue, the one nearest the year cells decides (needed for the accounting-ratio table; all 208 existing results unchanged).
* `citation_ok` accepts an ISO date when the page prints that calendar date; previously every date field would have failed the traceability check.
* Catalogue entries may use `type: date`, `nil_is_zero`, `first_pages`, and the pattern macros `{num} {cur} {date} {wd}` in `patterns` as well as `sources`.
