# Results on the "usecase 2 IPO Working Note" pack (Tonbo Imaging India Ltd)

Run: every public file and both redacted internal files registered, deterministic extraction only (no LLM), then `generate`. Compared with
`04 Expected Output/Tonbo imaging India limited.xlsx` and `.docx`. Wall time for extraction: **769 s** on a laptop CPU, almost all of it local OCR of the
two newspaper price-band advertisements (6 pages each, image-only) and the scanned policy extract. The RHP (554 pages) text pass is under two minutes.

| Documents | Type used | Result |
|---|---|---|
| RHP (554 pp) | `rhp` | issuer, issue, financials FY24-FY26 extracted with page citations |
| Anchor Intimation Letter | `anchor_letter` | 43 investor rows read; rows add up to the letter's own TOTAL (3,648,013 shares, INR 2,553,609,100) |
| Issue Information - NSE (printed 15-Oct-2026 12:25) and Security Parameters | `market_snapshot` | price range, lot, issue period, NII/retail portions |
| Rating Rationale | `rating_rationale` | Crisil BBB+/Stable read as a **bank-facility** rating (not promoted to an issuer rating) |
| Price-band ads (x2, image-only, text layer is control codes) | `price_band_ad` | OCRed; low-quality display type, used only as a cross-check |
| Policy extract (13 scanned pages, redacted) | `policy_extract` | OCR at 300 dpi; 6 of 10 rules encoded with clause heading, page and verbatim quote and verified against the text |
| Capital Market Exposure slide | `exposure_summary` | exposure INR 902.71 cr as on 30-Sep-2026; limits 40% / 15% of net worth; utilisation 4.41% (percentages kept as stated) |

## Field accuracy against the expected workbook (19 scored fields)
17 match, 0 missing, 2 differ. Mandatory-field completeness 88.9% (target 90%; the remainder are facts the pack does not carry).

| Differs | Ours | Expected | Why |
|---|---|---|---|
| promoters_percent_pre_offer | 17.43% (promoters, RHP p124) | 18.58% | the key uses promoters + promoter group (10,642,300 shares appear on RHP p129; the percentage is derived by the key, not printed) |
| net_worth_fy26 | INR 5,531.59 mn (RHP p409) | INR 6,108.4 mn | the figure 610.84 cr is not in any supplied document |

## Calculations (unrounded Decimal) against the expected workbook
EPS 8.882355919 (expected 8.882355919), P/E 78.8079 at 700 and 74.8675 at 665 (expected 78.8079 / 74.8675), post-issue market cap INR 4,009.747 cr (expected
4,009.747), anchor = 59.99999672% of QIB (QIB = 24,32,009 excl. anchor + 36,48,013), top-5 31.69%, top-10 51.37%, mutual funds 57.72% of the anchor book
(25 schemes, as the letter states), insurers 7.83%, mutual funds + insurers 65.55%. Price-to-book 7.25x on the RHP FY26 net worth (the expected workbook's 2.65x uses a different net worth).

## Controls and what is still open
- Policy: checksum of the supplied extract matches the encoded rules, but the result stays MANUAL_REVIEW: FREE_FLOAT_MIN, ISSUER_LIMIT, ANNUAL_IPO_LIMIT and
  CAPMKT_EXPOSURE_LIMIT have no readable clause in the redacted extract (the lines are blacked out in the image), and the extract states no policy version or effective date.
  The expected workbook's 10% free-float and 10% single-scrip limits therefore cannot be verified from the pack.
- Bid-scenario checks (bank holding, exposure headroom) need a proposed amount; none is in the input pack, so none is assumed.
- Long-term borrowings print "-" on RHP p92: kept MISSING, so total debt, capital employed, EV/EBITDA, EV/Sales, debt-to-equity and ROCE are "not calculated".
- Credit rating: only a facility rating is available, so CREDIT_RATING is MANUAL_REVIEW until a reviewer decides applicability.
- Security-parameters file has no visible access time; it is stamped with the time it was ingested.
- Exception report: 39 rows (29 missing fields, 5 policy uncertain, 4 unsupported calculations, 1 stale market data).


## Benchmark run (spec.yaml + gold.yaml), 2026-12-16

`python -m app.benchmark.run benchmark/uc2_pack/spec.yaml --out benchmark/out_uc2` (deterministic, no LLM; OCR pages read from the sha256 cache).
All seven criteria were MEASURED:

| Criterion | Result |
|---|---|
| Extraction accuracy | 100% (30/30 gold fields; gold = sample IPO Summary values plus hand-verified RHP / NSE values, see gold.yaml) |
| Numerical accuracy | 100% (14/14 metrics vs independent exact-fraction recomputation; 6/6 hand-verified: PAT margin 13.75%, P/E lower band 74.87, mcap/sales 11.06x, ROCE 14.54 / 27.41 / 67.76% with the reviewer zeros) |
| Source traceability | 100% (273/273; derived fields cite their inputs) |
| Policy compliance | 100% (10/10 checks return a status, 0 missing-input leaks, 4/4 hand-verified: free float 21.2528%, bank holding 0.5935%, allotment 23.80 cr, max shares 8,499,981 / allotment 339,990); the automated conclusion stays PARTIAL because 5 rules are unverified |
| Output completeness | 100% (14 sections) |
| Productivity | 86.8% saved, against an ESTIMATED manual baseline of 240 min + 30 min review (assumptions, no analyst was timed); system compute 1.8 min with a warm OCR cache |
| Usability and auditability | 100% (6/6 scripted steps) |

Timing: full run end to end 109 s wall with the OCR cache warm. The first extraction of the scanned pages is slow (about 35 min on this machine, 2,080 s for extraction while other jobs were running); the cache removes that on later runs.
