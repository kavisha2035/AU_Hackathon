# IPO Copilot (Team AUthority, UC2)

Decision support for IPO note and investment-working preparation (AU Bank DCM). Reference case: Tonbo Imaging India Ltd.

**AI extracts, code decides, humans approve.** The system never makes or executes an investment decision.

| Lane | What happens | Where |
|---|---|---|
| AI extracts | RHP section index, table parser + optional LLM (dual extraction), page citations verified against the cited page | `app/ingest`, `app/extract` |
| Code decides | Decimal-only unrounded calculations, versioned policy rules, source-conflict detection | `app/calc`, `app/policy`, `app/validate` |
| Humans approve | Reviewer corrections (reason + citation required), two-person citation acknowledgement, approval, versions, audit export | `app/audit`, `frontend/` |

Outputs per version: `IPO_Working.xlsx` (live formulas), IC Note (`.docx` + `.pdf`), exceptions report, audit CSV and `Version_Manifest.json` (see "Output consistency and versions").

## Status (read this first)

Built and tested end to end on a synthetic RHP, and **extraction has been run on the real Tonbo RHP** (554 pages, no PDF outline) against the hand-labelled gold set: 8 of 8 scored fields match with deterministic rules only, no LLM. The rest of the Tonbo pack (anchor letter, NSE pages, rating, exposure slide, scanned policy extract) has also been run (`ipo_copilot/benchmark/uc2_pack/RESULTS.md`); nothing has been run with a live LLM. The UC2 benchmark (`ipo_copilot/benchmark/uc2_pack/spec.yaml`, results in `RESULTS.md`) measures all seven criteria and passes them, with the productivity baseline a labelled estimate. Known gaps:

- Policy rules in `config/policy/rules.yaml`: 6 of 10 are encoded from the supplied scanned, redacted policy extract (the policy's own heading, page via `clause_ref`, verbatim `quote`) and verified against its OCR text; the checksum of that extract is recorded. The extract states no policy version or date, and the lines for free float, single-issuer, annual IPO and capital-market-exposure limits are blacked out, so those four rules stay `TBD`/unverified. The gate blocks only the unverified rules: verified rules keep their computed PASS/FAIL, and a rule whose clause is redacted (free float, RBI defaulter, single-issuer, annual IPO, capital-market exposure) shows **NOT VERIFIABLE (clause redacted in source)** with the figure marked "indicative, unverified" and no pass/fail. The overall policy result is PARTIAL while any rule is unverified (BLOCKED only if the policy checksum does not match). The 10% free-float figure is not in the supplied policy, so no threshold is shown for it. The capital-market limit uses the bank net worth entered under Bank parameters; if none is entered it is shown as DERIVED from the exposure slide (exposure / utilisation % x internal limit %) and labelled as not stated.
- Readers now exist for the anchor letter (per-investor table, reconciled to the letter's own totals), NSE issue-information/security-parameter pages (`market_snapshot`), rating rationales, and the exposure slide (`.pptx`). Price-band advertisements are OCR-only and low quality. Exposure, ratings and anchor allocations can still be entered through `PUT /cases/{id}/exposure`, `/ratings`, `/anchor` (a person's entry is never overwritten by a document).
- Section index: PDF outline if present, else the printed contents page (printed page numbers are converted to PDF pages), else a heading scan. Per-period fields (restated PAT) read their column from the table header (FY24, FY 2024, 2023-24, "March 31, 2024"); a part-year column such as "period ended June 30, 2026" is never taken for a fiscal year. Statements without ruling lines (as in the Tonbo RHP) are read from text rows. If a header is missing or ambiguous the parsers abstain rather than guess; set `col:` to force a column.
- The field catalogue now has 208 fields (9 original + 13 issue/capital-structure fields + 62 financial line items x 3 fiscal years, read from the RHP summary financials). On the real Tonbo RHP, 199 of the new/extended labelled fields match; those labels were transcribed by the AI assistant from the RHP and are marked `reviewed: false`, so they are reported separately from the human-labelled headline score until a person reviews them. Cells the RHP prints as `-` (nil) stay MISSING rather than becoming 0. Only the summary-financials statements are covered; segment, ratio and notes-level figures are not. `public_shareholding_post_issue` still has no checkable gold value (48,939,500 does not appear in the RHP).
- Units: money is INR million and share counts are converted to millions before ratios (EPS, P/E), because the RHP prints PAT in INR mn and shares as a raw count.
- Auth is a prototype: server-side users file, password login, in-memory sessions (see *Authentication* below); no SSO/MFA. Cases are saved as JSON under `data/cases/<id>/state.json` after every change and reloaded on start (no database, not encrypted). **Do not use for real data until SSO and proper storage are added.**
- Excel formulas are verified with a pure-Python evaluator (`pip install -e ".[xlcheck]"`; those tests skip otherwise) against the calc engine, including missing-input, zero and negative-denominator flags. They have not been opened in real Excel. OCR for scanned pages is described in the OCR section; it was exercised on synthetic image-only PDFs and a rasterised copy of the price-band advertisement, and on the real scanned (redacted) Investment Policy extract in the UC2 pack.
- The LLM paths have only been tested with fakes, never against the live API.

## Requirements

- Python 3.10+ (developed on 3.12), Node 18+ (frontend)
- Windows, macOS or Linux. PDF export uses PyMuPDF, so no LibreOffice is needed.

## Setup

This README is at the repository root; the project lives in the `ipo_copilot/` folder, and every command below runs from there unless it says otherwise.

Use a virtual environment. Installing into a shared global Python can upgrade packages other tools depend on.

```bash
cd ipo_copilot
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -e ".[dev]"           # app + pytest
# optional OCR for scanned pages:  pip install -e ".[ocr]"   (RapidOCR on onnxruntime; runs locally, no system binary)

cd frontend
npm install
```

Storage is JSON on disk (`data/cases/<id>/state.json`); there is no database. OCR is the local RapidOCR engine (no PaddleOCR, no cloud OCR). OCR output is cached by the sha256 of each rendered page image under `data/ocr_cache/`, so re-extracting the same scans is near-instant (`IPO_OCR_CACHE=off` disables it).

## Run

Two terminals. Start the API from the `ipo_copilot/` folder (config and `data/` are read relative to the working directory).

```bash
# 1. API  (http://localhost:8000, docs at /docs)
uvicorn app.api.main:app --port 8000

# 2. UI   (http://localhost:5173, proxies /api to :8000)
cd frontend && npm run dev
```

Production-style UI: `npm run build` then serve `frontend/dist`.

### Walkthrough in the UI

1. **Case setup**: create a case, upload the RHP and other documents (each shows its confidentiality; only public ones can ever reach an LLM), then run extraction.
2. **Fields**: each value shows its page citation and page image. Accept, correct (reason and a cited document and page are always required), or comment.
3. **Source conflicts**: where sources disagree the system lists both. A reviewer picks one and gives a rationale. Nothing is auto-picked.
4. **Bid scenarios**: enter bid scenarios, exposure and ratings, then run policy checks.
5. **Exceptions**: open high/critical items block approval. Unverified citations must be acknowledged by a second user.
6. **Generate** then **Approve** (approver role). Versions, diff and audit are in the "Versions and audit" panel.

In the default secure mode you sign in and the role comes from the server's users file; the role/user selectors exist only in explicit `dev-insecure` mode. Roles: analyst, reviewer, approver. Confidential fields are masked by role, and so are results derived from the confidential exposure summary (utilisation, headroom, limits). When a case holds confidential data, generated files can only be downloaded by a role cleared for it (approver). Create a case with `approvals_required=2` (up to 5) to require that many different approvers before a version is approved; any change after a partial sign-off resets the sign-offs.

### Optional: LLM features

Off by default; nothing leaves the machine unless enabled.

| Variable | Purpose |
|---|---|
| `IPO_LLM=anthropic` | Enables both the extraction LLM and the narrative LLM |
| `ANTHROPIC_API_KEY` | Credentials (never returned by any endpoint) |
| `IPO_LLM=openai_compat` | Any OpenAI-compatible endpoint: key in `LLM_API_KEY`, `IPO_LLM_BASE_URL` required, model in `IPO_LLM_MODEL` |
| `IPO_LLM_EXTRACT=off` | Field extraction stays deterministic; only the narrative uses the LLM |
| `IPO_LLM_BASE_URL` | Private / no-retention endpoint (strongly recommended) |
| `IPO_LLM_MODEL` | Default `claude-sonnet-5-5` |

```bash
set IPO_LLM=anthropic & set ANTHROPIC_API_KEY=...           # Windows cmd
export IPO_LLM=anthropic ANTHROPIC_API_KEY=...              # macOS/Linux
```

Rules that hold regardless of settings:
- Only documents marked **public** are sent (RHP excerpts). The policy extract and exposure summary are CONFIDENTIAL and never appear in any prompt.
- The narrative LLM sees placeholder *names* and public context, never values. Code fills the numbers. A guard rejects drafts containing figures, magnitude words or investment-decision language, then retries once; failures leave the section for a human.
- Extraction makes one call per RHP section (not per field). Results are cross-checked against the table parser; disagreement is a conflict for the reviewer. Every AI draft is audit-logged as `ai_narrative`.
- `GET /llm/status` shows whether it is enabled.

## Tests

```bash
python -m pytest -q
```

390 tests pass (`python -m pytest`, 2026-12-16) and cover calc, policy, ingest, extraction, validation, review/audit, API, benchmark and the LLM wiring (with fakes). If pytest fails loading unrelated plugins in a crowded global environment, use `python -m pytest -q -p no:cacheprovider --disable-plugin-autoload`.

## Benchmark

Scores the seven evaluation criteria (extraction, numerical, traceability, policy, completeness, productivity, usability).

```bash
python -m app.benchmark.run benchmark/demo/spec.yaml --out benchmark/out          # synthetic pack, deterministic only
python -m app.benchmark.run benchmark/tonbo/spec.yaml --out benchmark/out_tonbo   # real Tonbo RHP (place Red-Herring-Prospectus.pdf at the repo root; not committed)
python -m app.benchmark.run benchmark/demo/spec.yaml --out benchmark/out_llm --llm   # with LLMs (needs env above)
```

Exit code 1 if any measured criterion misses target; 2 if `--llm` is requested but unconfigured. Criteria without inputs (numerical, policy, productivity on the Tonbo spec) are reported NOT MEASURED, not scored. Completeness on an RHP-only run is low by nature: price band, valuation and anchor need later documents. The demo pack is synthetic and is expected to miss some targets.

Gold labels come from a workbook: `python -m app.benchmark.gold_import Gold.xlsx benchmark/tonbo/gold.yaml`, then add `contains` phrases for text fields and PDF `page`s by hand (the workbook cites printed page numbers; the system cites PDF pages, printed + 5 for this RHP). For the real run, add the Tonbo documents, a hand-labelled gold set and the bank's sample IPO Working/IC Note to a new spec. See `benchmark/README.md`.

## Configuration

| File | Content |
|---|---|
| `config/mandatory_fields.yaml` | Fields to extract: aliases, units, periods, `rhp_section` (one title or a list), `patterns` (regex, group 1 = value, a `[●]` capture means "not disclosed"), `na_patterns` (document says it does not apply), `tables`/`rules: false` to switch a source off |
| `config/ic_note_template.yaml` | IC Note sections per IPO type (Mainboard/SME), placeholders, RHP context sections |
| `config/ipo_types.yaml` | IPO type settings |
| `config/policy/rules.yaml` | Versioned policy rules; must be human-verified and checksummed |

If the real RHP's table-of-contents titles differ from `rhp_section` values (for example "Our Business", "Risk Factors"), update them or the section comes back as not found.

## Confidential data and known limitations

- The bank's policy extract and Capital Market Exposure summary are CONFIDENTIAL inputs. They are read locally, are never placed in an LLM prompt, are masked by role, and the files that hold them (`usecase 2_IPO Working Note/`, `data/`, `config/users.yaml`, the demo case state) are **not committed**. Outputs that contain exposure figures can only be downloaded by a role cleared for them.
- Policy: four rule lines are blacked out in the supplied extract, and it states no policy version or date; those rules are NOT VERIFIABLE until the unredacted clause is supplied. RBI defaulter status is a reviewer attestation only. Net worth of the bank is not in any document; enter it under Bank parameters.
- Sample IPO Working differences that are definitions, not errors: the sample's P/B of 2.65x adds the offer-for-sale issue size to the net-worth denominator (the IC note shows it as a labelled comparison line only), its net worth and promoter holding differ from the RHP's.
- AIF and NBFC anchor allocations stay MISSING: the anchor letter has no category column, and a category is only taken when an investor's own name states it.
- Interim figures (three months to 30 Jun 2026) are shown "not annualised" and never enter FY calculations.
- First extraction of scanned documents is slow (local OCR, minutes per large page); later runs read the page cache. Excel formulas were checked with a Python evaluator, not opened in Excel. No LLM has been run against a live API. Authentication is a prototype (no SSO/MFA).

## Layout

```
ipo_copilot/
  app/
    api/        FastAPI endpoints
    ingest/     document registry, PDF/OCR parsing, snapshots
    extract/    section index, table parser, LLM client, dual extractor
    validate/   source hierarchy, conflicts, exception report
    calc/       deterministic financial, anchor and limit math
    policy/     rules engine, rating logic, runner
    generate/   IPO Working (xlsx), IC Note (docx/pdf), narrative guard
    audit/      review session, versions, diff, audit export
    benchmark/  scoring harness
    pipeline.py Case orchestration     llm_factory.py env-driven LLM setup
  frontend/     React + Vite UI
  tests/        pytest suite
```

## OCR for scanned pages

A page with (almost) no text layer that contains an image, or that renders as non-blank, is read with a local OCR engine (RapidOCR, `pip install -e ".[ocr]"`). Page images never leave the machine, so the confidential policy extract can be OCRed too.

- Page numbers are the PDF's own (1-based), so citations and page images line up. `ParsedPage.method` is `text`, `ocr` or `blank` (a page whose pixels are verified empty); OCR pages carry the mean line confidence.
- OCR text is emitted one cell per line, like a text layer, so the text-row and pattern extractors work on it; consecutive multi-column rows are also returned as `tables`. Digit-only tokens get the usual `O`->`0`, `l`->`1` repair. Cited numbers are still checked against the OCR text.
- Failure is explicit, never an empty page: `OCRUnavailableError` (no engine installed), `OCRFailedError` (engine error, or no text on a page that is not blank), `LowOCRConfidenceError` (mean confidence below `IPO_OCR_MIN_CONFIDENCE`, default 0.60). They name the file and page; the API returns 422 and extraction jobs fail with that message. In the whole-document RHP scan, unreadable pages are recorded in `Case.ocr_notes` and only abort extraction if a page needed for a field is unreadable.
- Limits: small print is recovered less reliably than a text layer (the price-band simulation recovered 82% of 4+ character numbers at 200 dpi), and OCR can drop spaces between words, so patterns that need them may miss. Reviewers should check OCR-sourced values against the page image. OCR is slow on CPU (about a minute per dense page).

## Field coverage

`config/field_coverage.yaml` maps the problem statement's mandatory-field categories (issuer, issue, financial, valuation, market, risk, objects of the offer, anchor) to catalogue fields, or to a documented gap with the reason. `python -m app.benchmark.coverage <spec.yaml> --out <dir>` runs the pipeline on a document set and reports, per field, its source document types, the cited document and page, and its status (extracted, MISSING, NOT_APPLICABLE, conflict, low confidence). MISSING and NOT_APPLICABLE are kept separate. A catalogue field may name `sources:` per document type (Prospectus, Basis for Offer Price, Basis of Allotment, Post-Offer Report, Price Band advertisement, Anchor notice) and the extractor reads every registered document of those types, flagging disagreements as conflicts. See `ipo_copilot/benchmark/tonbo_multidoc/coverage_report.md` for the Tonbo run.

## Security notes

- Treat everything in `data/` as confidential. It is not encrypted.
- Keep API keys in the environment, not in files in this directory.
- Run behind SSO / a real identity provider before any non-local use (see *Authentication* for what the prototype does and does not cover).

## Authentication

- **Secure mode (default, fails closed).** Users sign in with `POST /auth/login` and send `Authorization: Bearer <token>`. The role comes from the server-side user record; `X-User`/`X-Role` headers are ignored. With no users file, login returns 503 and every protected endpoint returns 401. Any unrecognised `IPO_AUTH_MODE` value is treated as secure.
- **Users file** `config/users.yaml` (path via `IPO_USERS_FILE`; git-ignored, never commit it): `users: [{username: alice, role: reviewer, password_hash: "pbkdf2_sha256$..."}]`, roles `analyst|reviewer|approver`. Create a hash with `python -m app.auth hash` (min. 12 characters). See `config/users.example.yaml`.
- **Dev mode.** `IPO_AUTH_MODE=dev-insecure` re-enables self-asserted `X-User`/`X-Role` headers for local demos. It prints a startup warning, adds an `X-Auth-Mode` response header and shows a DEV-INSECURE badge in the UI. Anyone who can reach the server can claim approver; never use it with real data.
- **Limits of this prototype.** Static users file, PBKDF2 hashes, in-memory sessions (8 h, lost on restart), per-username login throttling (5 failures / 5 min). No SSO, MFA, password reset or per-case access control; every signed-in user can see all cases their role is cleared for.
- **Case ids** must match `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`; anything else is rejected, resolved paths must stay inside `data/cases/`, and creating a case whose id already exists returns 409 and never overwrites it.
- **Conflict observations**: only reviewers/approvers may set them (analysts get 403, including for clearing). Every update is audit-logged. Updating observations keeps existing resolutions when the conflicting values are unchanged; if the values change, the conflict is reopened and the earlier resolution is kept in its `history`.

## Extraction progress and cancellation
`POST /cases/{id}/extract/start` runs extraction as a background job; `GET /cases/{id}/extract/status` returns real counters (stage, pages or fields done of total, percent, elapsed); `POST /cases/{id}/extract/cancel` stops it. A cancelled or failed run changes nothing on the case. The UI polls this and shows a progress bar, a Stop button and success / failure / cancelled messages. The older synchronous `POST /cases/{id}/extract` still works.

## IC note labels
`[FACT]` extracted, `[CALC]` system calculation, `[AI]` AI narrative, `[PENDING REVIEWER]` a placeholder a human must fill (never labelled AI). Low-confidence values are marked UNVERIFIED and kept out of the AI narrative unless a reviewer accepts or corrects them.

## Output consistency and versions
- **One canonical value per field.** Outputs are built from the same effective fields that are frozen into the version snapshot, and `generate` asserts they match. Excel, Word, PDF, exceptions and audit CSV for a version therefore agree.
- **Corrections need evidence.** `POST /cases/{id}/fields/{name}/correct` returns 409 without a reason and a cited `doc_id` and `page`. Resolving a source conflict (`/conflicts/{field}/resolve`) always applies the chosen value as a cited correction, replacing any earlier correction, so the audit log and the outputs cannot disagree.
- **Stale outputs.** A correction made after generation opens a new version. `GET /cases/{id}/versions` returns `outputs_status` (`stale` when the files belong to an older version); the Versions tab shows a banner and the exception report gains a `stale_outputs` row. Approval is refused until outputs are generated for the current version. Earlier versions are never rewritten.
- **Manifest and verification.** Each `v{n}/` folder holds `Version_Manifest.json` (field values, metrics, sha256 of every file). `GET /cases/{id}/versions/{n}/verify` recomputes the hashes and compares them with the snapshot; full approval also writes `Approval_Record.json`. Output downloads carry `X-Output-Version` and `X-Outputs-Stale` headers.
- **Nil cells stay MISSING.** A table cell printed as "-" is never stored as 0; the field is MISSING with an excerpt naming the page. A reviewer may enter 0 with a citation. Until then dependent metrics (total debt, capital employed, EV multiples, debt-to-equity, ROCE) are reported as not calculated. `NOT_APPLICABLE` (for example fresh issue size in a pure offer for sale) is shown as such, not as 0.
- **Calculation inputs** follow the RHP's definitions: EBIT = EBITDA - depreciation and amortisation; capital employed = total equity - intangibles - capital work in progress + long- and short-term borrowings + deferred tax liabilities (net); total debt = long- plus short-term borrowings. See `app/calc/provenance.py`.
- **Anchor sheet** lists extracted `anchor_*` fields with document and page (MISSING shown as MISSING), reconciles category allocations to anchor shares and anchor share of the QIB portion, and marks the per-investor analysis "not calculated" until an allocation list is supplied via `PUT /cases/{id}/anchor`.
- **IC note and exceptions.** Items are labelled FACT, CALC, AI or PENDING REVIEWER; narrative sections with no draft stay PENDING. Exceptions also list missing inputs (anchor allocations, exposure summary, no figures assumed) and unverified calculations.

## Running a document pack (UC2 Tonbo pack)
Register the files with these types: Tonbo RHP `rhp`; Anchor Intimation Letter `anchor_letter`; NSE Issue Information and Security Parameters `market_snapshot` (each needs `retrieved_at`; use the time printed on the page, none is invented); Rating Rationale `rating_rationale`; price-band ads `price_band_ad`; policy extract `policy_extract` and Capital Market Exposure slide `exposure_summary` (both confidential, never sent to an LLM). Results and the comparison with the expected workbook are in `ipo_copilot/benchmark/uc2_pack/RESULTS.md`: 17 of 19 scored fields match, calculations (EPS, P/E, market cap) match to the digit, extraction took about 13 minutes because of local OCR.
- **OCR:** a page whose text layer is control codes (not just empty) is OCRed; images are rendered at up to 300 dpi but no larger than 2400 px on the long side. Image-only newspaper pages are slow (about a minute each).
- **Spaceless OCR text:** a document-source pattern that finds nothing is retried with spaces optional (display type often OCRs as `BID/OFFEROPENSON:THURSDAY,OCTOBER15,2026`).
- **Anchor letter:** rows that do not add up to the letter's TOTAL reject the whole table (reported as an `unparsed_document` exception). Categories (mutual fund, insurer) come only from the letter's own category tables; others are "other". Lock-in is "not calculated" unless supplied.
- **Ratings:** a rating of bank facilities stays a facility rating; the rating rule then asks a person to decide applicability.
- **Exposure slide:** limits expressed as a % of net worth stay percentages; no rupee limit is derived.
- **Policy verification** tolerates OCR spacing and quote marks (letters and digits compared in order); the number in the threshold must still appear in the quote and the clause heading must precede it.

