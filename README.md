# IPO Copilot (Team AUthority, UC2)

Decision support for IPO note and investment-working preparation (AU Bank DCM). Reference case: Tonbo Imaging India Ltd.

**AI extracts, code decides, humans approve.** The system never makes or executes an investment decision.

| Lane | What happens | Where |
|---|---|---|
| AI extracts | RHP section index, table parser + optional LLM (dual extraction), page citations verified against the cited page | `app/ingest`, `app/extract` |
| Code decides | Decimal-only unrounded calculations, versioned policy rules, source-conflict detection | `app/calc`, `app/policy`, `app/validate` |
| Humans approve | Reviewer corrections (reason + citation required), two-person citation acknowledgement, approval, versions, audit export | `app/audit`, `frontend/` |

Outputs per approved version: `IPO_Working.xlsx` (live formulas), IC Note (`.docx` + `.pdf`), exceptions report, audit CSV.

## Status (read this first)

Built and tested end to end on a synthetic RHP, and **extraction has been run on the real Tonbo RHP** (554 pages, no PDF outline) against the hand-labelled gold set: 8 of 8 scored fields match with deterministic rules only, no LLM. Not yet run on the rest of the Tonbo pack (anchor letter, ads, exposure summary, policy) or with a live LLM. Known gaps:

- Policy rules in `config/policy/rules.yaml` are placeholders (clause refs `TBD`, no checksum, unverified). **While unverified, every policy result is forced to MANUAL_REVIEW.** A human must fill clauses from the scanned policy and set the checksum.
- Parsers for anchor letter, NSE snapshots, ads, exposure summary, ratings and policy do not exist yet. Exposure, ratings and anchor allocations are entered by a reviewer/approver through `PUT /cases/{id}/exposure`, `/ratings`, `/anchor` (API only, no UI form yet), as are conflict observations and bid scenarios.
- Section index: PDF outline if present, else the printed contents page (printed page numbers are converted to PDF pages), else a heading scan. Per-period fields (restated PAT) read their column from the table header (FY24, FY 2024, 2023-24, "March 31, 2024"); a part-year column such as "period ended June 30, 2026" is never taken for a fiscal year. Statements without ruling lines (as in the Tonbo RHP) are read from text rows. If a header is missing or ambiguous the parsers abstain rather than guess; set `col:` to force a column.
- The field catalogue is still 9 starter fields. Only 9 of them have gold labels, and `public_shareholding_post_issue` has none that can be checked: the gold value 48,939,500 does not appear in the RHP, so it is marked provisional and excluded from the score.
- Units: money is INR million and share counts are converted to millions before ratios (EPS, P/E), because the RHP prints PAT in INR mn and shares as a raw count.
- Auth is a header stub (`X-User`, `X-Role`); the audit log records the role used, but nothing verifies who the caller is. Cases are saved as JSON under `data/cases/<id>/state.json` after every change and reloaded on start (no database, not encrypted). **Do not use for real data until SSO and proper storage are added.**
- Excel formulas are verified with a pure-Python evaluator (`pip install -e ".[xlcheck]"`; those tests skip otherwise) against the calc engine, including missing-input, zero and negative-denominator flags. They have not been opened in real Excel. OCR engines are optional and untested.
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
# optional OCR for scanned pages:  pip install -e ".[ocr]"   (PaddleOCR, falls back to Tesseract; Tesseract also needs its system binary)

cd frontend
npm install
```

`pyproject.toml` lists `sqlalchemy` and `psycopg` for the planned Postgres store; they are not used yet.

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
2. **Fields**: each value shows its page citation and page image. Accept, correct (reason required; a citation is required if the original had no source), or comment.
3. **Source conflicts**: where sources disagree the system lists both. A reviewer picks one and gives a rationale. Nothing is auto-picked.
4. **Bid scenarios**: enter bid scenarios, exposure and ratings, then run policy checks.
5. **Exceptions**: open high/critical items block approval. Unverified citations must be acknowledged by a second user.
6. **Generate** then **Approve** (approver role). Versions, diff and audit are in the "Versions and audit" panel.

Switch role and user from the header selectors. Roles: analyst, reviewer, approver. Confidential fields are masked by role, and so are results derived from the confidential exposure summary (utilisation, headroom, limits). When a case holds confidential data, generated files can only be downloaded by a role cleared for it (approver). Create a case with `approvals_required=2` (up to 5) to require that many different approvers before a version is approved; any change after a partial sign-off resets the sign-offs.

### Optional: LLM features

Off by default; nothing leaves the machine unless enabled.

| Variable | Purpose |
|---|---|
| `IPO_LLM=anthropic` | Enables both the extraction LLM and the narrative LLM |
| `ANTHROPIC_API_KEY` | Credentials (never returned by any endpoint) |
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

67 tests cover calc, policy, ingest, extraction, validation, review/audit, API, benchmark and the LLM wiring (with fakes). If pytest fails loading unrelated plugins in a crowded global environment, use `python -m pytest -q -p no:cacheprovider --disable-plugin-autoload`.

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

## Security notes

- Treat everything in `data/` as confidential. It is not encrypted.
- Keep API keys in the environment, not in files in this directory.
- Run behind real authentication before any non-local use. The `X-User`/`X-Role` headers can be set by any caller.
