<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/banner-dark.svg">
    <img src="docs/img/banner-light.svg" alt="IPO Copilot · AI extracts. Code decides. Humans approve." width="100%">
  </picture>
</p>

# IPO Copilot · AI extracts. Code decides. Humans approve.

**Team AUthority · AUreka Hackathon (AU Bank) · UC2: IPO Note and Investment Working automation**
From a 400-page RHP to a cited IC Note and a live-formula IPO Working in minutes, with every number traceable to a document and page.

![live](https://img.shields.io/badge/live_demo-13.53.89.228%3A8000-blue) ![tests](https://img.shields.io/badge/tests-390%20passing-brightgreen) ![python](https://img.shields.io/badge/python-3.10%2B-blue) ![LLM](https://img.shields.io/badge/LLM-off%20by%20default-lightgrey) ![citations](https://img.shields.io/badge/traceability-273%2F273%20facts-brightgreen) ![policy](https://img.shields.io/badge/policy-PARTIAL%20(redacted%20clauses)-orange) ![decisions](https://img.shields.io/badge/investment%20decisions%20made-0-red)

> [!IMPORTANT]
> The system never makes or executes an investment decision. Bank policy and exposure data are confidential, are never sent to an LLM, and are not in this repository.

## Live Demo (Deployed on AWS EC2)

- **Web App:** <http://13.53.89.228:8000>
- **API Docs (Swagger):** <http://13.53.89.228:8000/docs>
- **Demo Credentials (`approver` role):** Username `approver1` · Password `Kavisha@2005`
- **Pre-loaded Case:** `tonbo_ipo_2026` (9 registered documents, 282 extracted fields with side-by-side page images)

## For judges: 3 minutes

| Step | Where | What you should see |
|---|---|---|
| 1. Open the demo case | `python scripts/load_demo_case.py`, then the UI | 282 fields, each with a cited page image |
| 2. Click `price_band_upper` | Fields & Evidence | Value, source document, page, and the page image |
| 3. Click `roce` | Calculated metrics | Every input with its document and page; a missing input blocks the metric |
| 4. Run checks | Bid & Policy | **PARTIAL**: 6 verified rules computed, 5 redacted rules NOT VERIFIABLE |
| 5. Regenerate | Versions & Audit | `IPO_Working.xlsx`, `IC_Note.pdf`, `Exception_Report.xlsx`, `Audit_Log.csv` and a hashed manifest |

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/pipeline-dark.svg">
    <img src="docs/img/pipeline-light.svg" alt="Nothing is approved that cannot be traced: 6-step IPO Copilot pipeline" width="100%">
  </picture>
</p>

## Proof

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/proof-tests-dark.svg"><img src="docs/img/proof-tests-light.svg" alt="390 tests passing" width="24%"></picture>&nbsp;<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/proof-trace-dark.svg"><img src="docs/img/proof-trace-light.svg" alt="273/273 facts traced" width="24%"></picture>&nbsp;<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/proof-metrics-dark.svg"><img src="docs/img/proof-metrics-light.svg" alt="100% numerical accuracy" width="24%"></picture>&nbsp;<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/proof-time-dark.svg"><img src="docs/img/proof-time-light.svg" alt="86.8% time saved" width="24%"></picture>
</p>

```mermaid
flowchart LR
  A[RHP, anchor letter, NSE pages, rating, ads] --> B[Ingest + OCR]
  B --> C[Extract: tables, rows, regex, optional LLM]
  C --> D[Verify citation on cited page]
  D --> E[Calc engine: Decimal, unrounded, lineage]
  E --> F[Policy engine: versioned rules + gate]
  F --> G[Human review: accept, correct, approve]
  G --> H[IPO Working, IC Note, Exceptions, Audit, Manifest]
```

| Lane | Rule |
|---|---|
| **AI extracts** | Deterministic parsers first; an optional LLM only gives a second opinion on public text |
| **Code decides** | Unrounded Decimal maths and versioned policy rules. A missing input gives "not calculated", never zero |
| **Humans approve** | Corrections need a reason and a cited page. Unverified citations need a second user |

## What's live, what's simulated

| Area | State |
|---|---|
| Extraction, calculations, outputs, audit | Real, on the Tonbo RHP and pack |
| Policy: 6 rules | Verified against the supplied extract, with page and quote |
| Policy: 5 rules | Clause redacted in source, so NOT VERIFIABLE (never guessed) |
| LLM narrative and extraction | Implemented and fake-tested only; off by default |
| Auth and storage | Prototype only (JSON on disk, no SSO) |

## Verify it yourself in 3 commands

```bash
pip install -e ".[dev,ocr]"
python -m pytest -q                                   # 390 tests
python -m app.benchmark.run benchmark/demo/spec.yaml --out benchmark/out
```

## Screenshots

<p align="center">
  <img src="docs/img/dashboard.png" width="49%" alt="Cases Dashboard" />&nbsp;<img src="docs/img/ingest.png" width="49%" alt="Document ingestion and source conflicts" /><br>
  <img src="docs/img/evidence.png" width="49%" alt="Fields and Evidence with live RHP page image" />&nbsp;<img src="docs/img/policy.png" width="49%" alt="Policy checks with NOT VERIFIABLE rules" /><br>
  <img src="docs/img/ic_note.png" width="60%" alt="IC Note and frozen version outputs" />
</p>
<p align="center"><sub><b>Top:</b> Cases Dashboard · Document Ingestion &amp; Conflicts &nbsp;|&nbsp; <b>Middle:</b> Fields &amp; Evidence · Policy Gate (PARTIAL) &nbsp;|&nbsp; <b>Bottom:</b> IC Note &amp; Outputs</sub></p>
## Contents

1. [At a glance](#1-at-a-glance)
2. [Quick start](#2-quick-start)
3. [Installation in detail](#3-installation-in-detail)
4. [Running the application](#4-running-the-application)
5. [Using the application (step by step)](#5-using-the-application-step-by-step)
6. [How it works](#6-how-it-works)
7. [Calculations and policy rules](#7-calculations-and-policy-rules)
8. [Outputs, versions and audit](#8-outputs-versions-and-audit)
9. [Optional LLM features](#9-optional-llm-features)
10. [OCR for scanned documents](#10-ocr-for-scanned-documents)
11. [Configuration files](#11-configuration-files)
12. [Security, roles and confidential data](#12-security-roles-and-confidential-data)
13. [API reference](#13-api-reference)
14. [Testing and benchmark](#14-testing-and-benchmark)
15. [Repository layout](#15-repository-layout)
16. [Status and known limitations](#16-status-and-known-limitations)
17. [Troubleshooting](#17-troubleshooting)
18. [Team, license and contributing](#18-team-license-and-contributing)

---

## 1. At a glance

### The three lanes

| Lane | What happens | Code |
|---|---|---|
| **AI extracts** | The RHP is indexed by section; a deterministic table / text-row / regex parser reads each field and an optional LLM gives a second opinion. The cited page is re-checked against the extracted value. Scanned pages are read by a local OCR engine. | `app/ingest`, `app/extract` |
| **Code decides** | Decimal-only, unrounded financial calculations; versioned policy rules with a verification gate; source-conflict detection; a ranked exception report. | `app/calc`, `app/policy`, `app/validate` |
| **Humans approve** | Reviewer corrections (reason **and** a cited document + page are mandatory), conflict resolution, two-person acknowledgement of unverified citations, approval by one or more approvers, version history, diff and audit export. | `app/audit`, `frontend/` |

### What you get per version

Each time outputs are generated, a frozen folder `v{n}/` is written, all built from the same snapshot:

| File | Content |
|---|---|
| `IPO_Working.xlsx` | Live-formula workbook: extracted fields, financial inputs and ratios, scenarios, policy checks, anchor analysis, **Interim** (3 months to 30 Jun 2026, not annualised), **Peers**, exceptions, sources, documents |
| `IC_Note.docx` / `IC_Note.pdf` | IC Note: executive summary, company, objects and BRLMs, issue details, strengths, strategies, financials, valuation, peers, risks, anchor, exposure, compliance, recommendation (left blank for a human), key-financials annex. Every line is labelled `[FACT]`, `[CALC]`, `[AI]` or `[PENDING REVIEWER]` with its source |
| `Exception_Report.xlsx` | Missing, unverified, conflicting, stale and unsupported items, ranked by severity |
| `Audit_Log.csv` | Every extraction, correction, acceptance, policy run, regeneration and approval, with user, role, reason, timestamp and version |
| `Version_Manifest.json` | Field values, metric results, snapshot sha256 and the sha256 of every file in the folder |

---

## 2. Quick start

Prerequisites: Python 3.10+ (developed on 3.12) and Node 18+. All commands run from the repository root.

```bash
# 1. Python environment
python -m venv .venv
.venv\Scripts\activate                 # Windows      (macOS / Linux: source .venv/bin/activate)
pip install -e ".[dev,ocr]"            # app + pytest + local OCR engine

# 2. Frontend
cd frontend && npm install && cd ..

# 3. Run the tests (optional, about 4 minutes)
python -m pytest -q

# 4. Start the API (terminal 1)
set IPO_AUTH_MODE=dev-insecure         # local demo only, see section 12 (macOS / Linux: export ...)
uvicorn app.api.main:app --port 8000

# 5. Start the UI (terminal 2)
cd frontend && npm run dev             # http://localhost:5173
```

Open <http://localhost:5173>. With `IPO_AUTH_MODE=dev-insecure` you pick a user and a role in the sidebar; without it you must create a users file first (section 12). Then follow the [walkthrough](#5-using-the-application-step-by-step).

> The sample documents (RHP, anchor letter, NSE pages, rating rationale, advertisements, the bank's redacted policy extract and exposure slide) are **not** in the repository. Place them yourself and upload them in the UI (or point a benchmark spec at them).

---

## 3. Installation in detail

### 3.1 Requirements

| Item | Version / note |
|---|---|
| Python | 3.10 or newer (3.12 used for development) |
| Node.js | 18 or newer (only for the UI) |
| OS | Windows, macOS or Linux. PDF export uses PyMuPDF, so **no LibreOffice or Word is needed** |
| Disk | The JSON store and the OCR cache live under `data/` (git-ignored) |

### 3.2 Python environment

Use a virtual environment; installing into a shared global Python can upgrade packages other tools depend on.

```bash
python -m venv .venv
.venv\Scripts\activate                 # macOS / Linux: source .venv/bin/activate
pip install -e ".[dev]"                # FastAPI, PyMuPDF, pdfplumber, openpyxl, python-docx, pytest ...
```

Optional extras:

| Extra | Command | Why |
|---|---|---|
| OCR | `pip install -e ".[ocr]"` | RapidOCR on onnxruntime (local, no system binary). Needed for scanned PDFs such as the policy extract and newspaper advertisements |
| Excel check | `pip install -e ".[xlcheck]"` | A pure-Python formula evaluator; the tests that compare workbook formulas with the calculation engine skip without it |

`pyproject.toml` also lists `anthropic` for the optional LLM; nothing is sent anywhere unless you enable it (section 9).

### 3.3 Frontend

```bash
cd frontend
npm install
```

### 3.4 Storage

Cases are saved as JSON after every change: `data/cases/<case_id>/state.json`, with the uploaded documents under `registry/` and each generated version under `v1/`, `v2/` ... There is no database. Treat `data/` as confidential: it is **not encrypted** and is git-ignored.

---

## 4. Running the application

### 4.1 API

Start from the repository root (config and `data/` are read relative to the working directory):

```bash
uvicorn app.api.main:app --port 8000          # http://localhost:8000, interactive docs at /docs
```

### 4.2 UI

```bash
cd frontend
npm run dev                                   # http://localhost:5173, proxies /api to :8000
npm run build                                 # production bundle in frontend/dist
```

### 4.3 Signing in

| Mode | How | Use |
|---|---|---|
| **Secure (default)** | Password login against `config/users.yaml`; the role comes from the server-side record | Anything beyond a local demo |
| **Dev-insecure** | `IPO_AUTH_MODE=dev-insecure`: self-asserted user and role, shown with a DEV-INSECURE badge | Local demos and the automated tests only |

Create the users file once (it is git-ignored):

```bash
cp config/users.example.yaml config/users.yaml        # Windows: copy
python -m app.auth hash                               # prompts for a password (min. 12 characters), prints a hash
# paste each hash into config/users.yaml; roles: analyst | reviewer | approver
```

### 4.4 Loading a prepared demo case

Extraction of scanned documents is slow the first time (section 10). To start a demo with extraction, policy and outputs already done:

```bash
python scripts/load_demo_case.py [--from DIR] [--force]       # copies DIR to data/cases/demo
```

`DIR` defaults to `benchmark/uc2_pack/demo_state` (or `$IPO_DEMO_STATE`): a case folder from an earlier run. It contains redacted internal bank data, so it is **not committed**; build it once by running the pack and copying that case folder.

### 4.5 Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `IPO_AUTH_MODE` | secure | `dev-insecure` enables header-based users (local only) |
| `IPO_USERS_FILE` | `config/users.yaml` | Path of the users file |
| `IPO_LLM` | off | `anthropic` or `openai_compat` (section 9) |
| `ANTHROPIC_API_KEY` / `LLM_API_KEY` | – | Credentials, never returned by any endpoint |
| `IPO_LLM_BASE_URL`, `IPO_LLM_MODEL` | – / `claude-sonnet-5-5` | Private endpoint and model |
| `IPO_LLM_EXTRACT` | on | `off`: extraction stays deterministic, only the narrative uses the LLM |
| `IPO_OCR_MIN_CONFIDENCE` | 0.60 | Reject OCR pages whose mean confidence is lower |
| `IPO_OCR_CACHE` | on | `off` disables the OCR page cache |
| `IPO_OCR_CACHE_DIR` | `data/ocr_cache` | Location of the OCR cache |

---

## 5. Using the application (step by step)

Roles: **analyst** (upload, extract, enter inputs), **reviewer** (accept, correct, resolve conflicts, generate), **approver** (approve, download outputs that contain confidential data). A case can require 1 to 5 distinct approvers (`approvals_required`).

The sidebar shows the case, the exception count and the five case tabs.

### 5.1 Setup and conflicts

1. **Create a case** (Create Case): an id (`[A-Za-z0-9][A-Za-z0-9_-]{0,63}`), IPO type (mainboard or SME) and the number of approvals required.
2. **Upload documents** and give each a **type**. The type decides which parser reads it and whether it may ever reach an LLM.

   | Document | Type | Confidentiality |
   |---|---|---|
   | Red Herring Prospectus | `rhp` | public |
   | Prospectus | `prospectus` | public |
   | Price band advertisement | `price_band_ad` | public |
   | Basis for Offer Price / Basis of Allotment / Post-offer report | `basis_for_offer_price`, `basis_of_allotment`, `post_offer_report` | public |
   | Anchor intimation letter | `anchor_letter` | public |
   | NSE issue information, security parameters | `market_snapshot` (give the retrieval time printed on the page; if none is stated the exception report says so) | public |
   | Credit rating rationale | `rating_rationale` | public |
   | Bank investment policy extract | `policy_extract` | **confidential** |
   | Capital Market Exposure summary (`.pptx`) | `exposure_summary` | **confidential** |

3. **Run extraction.** It runs as a background job with real progress (stage, pages or fields done, percent, elapsed) and a Stop button. A cancelled or failed run changes nothing.
4. **Resolve source conflicts.** Where two documents disagree (for example the RHP and the price-band advertisement) both values are listed. A reviewer picks one and writes a rationale; nothing is auto-picked. The choice is stored as a cited correction.

### 5.2 Fields and evidence

Every extracted field shows value, unit, period, document, page, confidence and status (Verified, Corrected, Low confidence, Conflict, Missing, N/A per RHP). Selecting a field shows the **page image** beside the value.

- **Accept** a value, **Correct** it (a reason, a cited document and a page are always required), or **Comment**.
- A corrected value whose cited page does not contain it becomes an *unverified citation*; it blocks approval until a **second user** acknowledges it.
- A cell the RHP prints as `-` (nil) stays **MISSING**; it is never turned into 0. A reviewer may enter 0 with a page citation, which unlocks the dependent metrics (debt, ROCE, EV multiples).
- Values the documents imply but do not print are **derived in code** and labelled `DERIVED (CALC)` with every input and its page: total QIB (= QIB excluding anchor + anchor shares), net offer (= offer for sale − employee reservation, cross-checked against QIB + NII + retail) and the number of anchor investors.
- The **Calculated metrics and lineage** table lists every metric with its status; click a row to see each input, the field it came from and its document and page.

### 5.3 Reviewer inputs (Inputs tab)

Things no document can supply. Enter them once; nothing is assumed when they are blank.

| Input | Used for |
|---|---|
| Bid scenarios: bid amount (INR) and expected subscription multiple | Maximum shares, expected allotment, bank holding, industry/group limit |
| Existing exposure (issuer, annual IPO, capital market, industry/group) and limits | Exposure limit checks |
| Credit rating (grade, outlook, whether it is the issuer's or a facility rating) | CREDIT_RATING |
| Bank parameters in crore: paid-up capital and reserves, net worth, capital funds | Capital-market limit (internal limit % × net worth) |
| Tech-led company (yes / no) | PROFITABILITY needs 3 profitable years, or 2 if tech-led |
| RBI defaulter attestation (pass / fail + note) | RBI_DEFAULTER |
| Days money is blocked | Reported with the scenarios |
| Grey market premium (value, source, date) | Shown as unofficial and timestamped, never used in a rule |
| As-of date (default 17 Oct 2026) | Staleness check of market snapshots |

### 5.4 Bid scenarios and policy

Add one or more scenarios (name, bid amount, expected subscription multiple) and **Run checks**. Each scenario gets maximum shares, expected allotment, bank holding and limit tests. The table shows rule, clause, threshold, actual, status and note. See [section 7.3](#73-policy-engine) for the statuses.

### 5.5 Versions, outputs and audit

1. **Generate** freezes the current values as a new version and writes `v{n}/`. Generating again with nothing changed returns the existing files and opens no new version.
2. **Exceptions** lists what blocks approval (high/critical items open).
3. **Approve** (approver role). With `approvals_required = 2..5`, that many different approvers must sign; any change after a partial sign-off resets the sign-offs.
4. **Diff** compares any two versions (fields and metrics); **Audit** exports the log; **Verify** re-computes file hashes against the manifest.

A correction after generation opens a new version and marks the earlier outputs stale; approval is refused until outputs exist for the current version. Earlier versions are never rewritten.

---

## 6. How it works

### 6.1 Pipeline

```
upload ─► registry (sha256, type, confidentiality)
       ─► parse (text layer │ local OCR for scans) ─► section index
       ─► extract: table parser + text rows + regex  (+ optional LLM, public docs only)
                 + structured readers: anchor letter, exposure slide, rating rationale, NSE pages
                 + RHP lists/tables: strengths, strategies, BRLMs, objects, peer table
       ─► derive (QIB, net offer, anchor investors) ─► reconcile sources ─► conflicts
       ─► calculations (lineage, trust status) ─► policy engine ─► exceptions
       ─► human review (accept / correct / resolve / acknowledge)
       ─► generate (one snapshot ─► workbook, IC note, exceptions, audit, manifest) ─► approve
```

### 6.2 Extraction details

- **Section index:** the PDF outline if present, otherwise the printed contents page (printed page numbers are converted to PDF pages), otherwise a heading scan.
- **Field catalogue** (`config/mandatory_fields.yaml`): about 280 fields — issuer, issue, financial line items for FY24–FY26 plus the interim three-month column, valuation, market, risk, objects, anchor. Each lists aliases, unit, period, the RHP section it lives in, and regex patterns; some name per-document-type `sources:` (prospectus, price band ad, anchor letter, market snapshot ...).
- **Periods:** a column is chosen from the table **header** (FY24, "March 31, 2024", 2023-24). A part-year column such as "three months ended June 30, 2026" is never taken for a fiscal year; the parser abstains if a header is missing or ambiguous.
- **Units:** money is INR million; share counts are converted to millions before ratios.
- **Multiple documents:** every registered document of a type is read; disagreements become conflicts. Display-type OCR with no spaces (for example `BID/OFFEROPENSON:THURSDAY,OCTOBER15,2026`) is retried with spaces optional.
- **Structured readers:** the anchor letter (per-investor table that must reconcile to the letter's own TOTAL, otherwise the whole table is rejected and reported), NSE issue-information pages, rating rationales (facility ratings stay facility ratings), the exposure `.pptx`, and the RHP's heading lines, BRLMs, objects and peer-comparison table.
- **Citation check:** a value is *Verified* only if it appears on the cited page; low-confidence values are tagged UNVERIFIED and kept out of any AI narrative.

### 6.3 Trust and lineage

Every calculated metric records the extracted field, document and page behind each input (through any chain of calculations) and an overall status: **verified**, **unverified** (an input is low-confidence or uncited) or **not calculated** (an input is missing, with the reason). The number itself is never altered by its trust status.

---

## 7. Calculations and policy rules

### 7.1 Metric definitions

All values are `Decimal` and unrounded; display rounds only at the end. FY26 is used unless noted. Definitions follow the RHP's own.

| Metric | Formula |
|---|---|
| `ebitda_margin` | EBITDA ÷ revenue from operations |
| `pat_margin` | PAT ÷ **total income** |
| `revenue_growth`, `pat_growth` | (current − previous) ÷ previous, only for comparable (12-month) periods |
| `roe` | PAT ÷ **average net worth** = PAT ÷ ((net worth FY26 + net worth FY25) ÷ 2), unrounded |
| `roce` | EBIT ÷ capital employed. EBIT = EBITDA − D&A; capital employed = total equity − intangibles − capital WIP + long- and short-term borrowings + deferred tax liability (net) |
| `debt_to_equity` | total debt ÷ net worth; total debt = long-term + short-term borrowings (lease liabilities excluded) |
| `eps` | PAT ÷ post-issue shares |
| `pe` | market cap at the **upper** band ÷ PAT (labelled "pe (upper band)") |
| `pe_lower_band` | market cap at the lower band ÷ PAT |
| `price_to_book` | market cap ÷ RHP net worth (primary). The sample IC working's 2.65x adds the offer-for-sale issue size to the denominator; it is shown as a labelled comparison line only |
| `mcap_to_sales` | market cap ÷ revenue from operations |
| `ev_to_ebitda`, `ev_to_sales` | (market cap + total debt − cash and bank balances) ÷ EBITDA / revenue |

Rules that always hold: a missing input gives **not calculated**, never zero; a zero or negative denominator is flagged; the interim column (three months to 30 Jun 2026) is **not annualised** and never enters an FY calculation.

### 7.2 Bid maths

For a scenario with bid amount *B*, upper price *P*, lot *L* and expected subscription multiple *m*:

```
maximum shares   = floor(B / P / L) × L
expected allotment = floor(maximum shares / m / L) × L
bank holding %   = allotment ÷ post-issue shares × 100
```

Example (Tonbo, bid ₹595 cr, multiple 25, lot 21, price ₹700): maximum 8,499,981 shares; allotment 339,990 shares = ₹23.80 cr; holding 0.5935%. The IC Note prints these as "indicative maximum, not a decision" followed by a `[PENDING REVIEWER]` decision line.

### 7.3 Policy engine

Rules live in `config/policy/rules.yaml`, with the policy's own clause heading and page (`clause_ref`), a verbatim `quote`, a `verified` flag and the sha256 of the policy document they were encoded from.

| Rule | Clause (supplied extract) | Test | State |
|---|---|---|---|
| CREDIT_RATING | Rating, p.40 | Issuer rating ≥ BBB− with stable outlook. A facility rating gives CONDITIONAL: "pass if reviewer accepts as issuer rating" | verified |
| MIN_MCAP | Post-issue market capitalisation, p.40 | ≥ ₹2,000 cr, tested at both band ends | verified |
| PROFITABILITY | Other limits, p.40 | 3 profitable years (2 if tech-led, a reviewer input) | verified |
| BANK_HOLDING_MAX | Other limits, p.40 | Bank holding after allotment < 1% | verified |
| INDUSTRY_GROUP_MAX | Other limits, p.40 | Expected allotment (bid ÷ multiple) ≤ ₹50 cr; existing industry/group exposure is added only if entered | verified |
| STOP_LOSS | Stop loss limits, p.45 | Trigger price = 95% of acquisition price (monitoring) | verified |
| FREE_FLOAT_MIN | redacted | Figure shown (offer for sale ÷ post-issue shares); no threshold, no verdict | NOT VERIFIABLE |
| RBI_DEFAULTER | not in extract | Reviewer attestation | NOT VERIFIABLE |
| ISSUER_LIMIT, ANNUAL_IPO_LIMIT | redacted | Limits from the exposure summary | NOT VERIFIABLE |
| CAPMKT_EXPOSURE_LIMIT | redacted | Internal limit % (slide) × bank net worth | NOT VERIFIABLE |

**How the gate behaves**

- **Only unverified rules are blocked.** Verified rules keep their computed PASS / FAIL / CONDITIONAL.
- A rule with a redacted clause shows **NOT VERIFIABLE (clause redacted in source)**, with the computed figure marked *indicative, unverified*, and no pass/fail.
- **Overall result:** `COMPLETE` (every rule verified), `PARTIAL` (some unverified; the current state) or `BLOCKED` (the policy checksum does not match, so every rule is held for manual review).
- The capital-market limit uses the net worth entered under Bank parameters. If none is entered it is shown as **DERIVED from the slide** (exposure ÷ utilisation % × internal limit %: ₹902.71 cr ÷ 4.41% × 15%) and labelled as not stated — never presented as a stated limit.
- Policy and exposure data never appear in any LLM prompt; results derived from the exposure summary are masked for roles that are not cleared.

To verify rules against a policy document: `python -m app.policy.verify --policy <file> --version "<version>" --effective-date <date> --write <out.yaml>`. A rule is set `verified: true` only when its clause, quote and threshold are found in the policy text (tolerant of OCR spacing).

### 7.4 Anchor analysis

Per-investor allocations (from the anchor letter, or `PUT /cases/{id}/anchor`) give: top 5 / top 10 share, domestic institutional share, mutual-fund scheme count, anchor share of the QIB portion, both lock-in clauses (50% for 90 days, 50% for 30 days, read from the RHP) and a category split. Categories come only from the letter's own category tables or an investor's own name; AIF and NBFC stay MISSING when the documents do not state them. The offer structure (net offer, QIB 50%, NII 15%, retail 35%) is reconciled to the documents within one share.

---

## 8. Outputs, versions and audit

- **One canonical value per field.** Every output of a version is built from the snapshot frozen for it; `generate` asserts that the live values equal the snapshot.
- **Evidence for every correction.** `POST /cases/{id}/fields/{name}/correct` returns 409 without a reason and a cited `doc_id` and `page`.
- **Stale outputs.** A change after generation opens a new version and raises a `stale_outputs` exception; downloads carry `X-Output-Version` and `X-Outputs-Stale` headers.
- **No-op regeneration.** If the snapshot, policy results, inputs, anchor rows, RHP lists and narrator are unchanged, `generate` returns the existing files (`"unchanged": true`).
- **Manifest and verification.** `GET /cases/{id}/versions/{n}/verify` recomputes every file hash and compares the manifest with the stored snapshot. Full approval writes `Approval_Record.json`.
- **IC note labels.** `[FACT]` extracted, `[CALC]` system calculation, `[AI]` AI narrative, `[PENDING REVIEWER]` a human placeholder (never labelled AI). The Recommendation section contains calculated lines only and a blank decision line.
- **Exceptions** are ranked by severity and grouped: missing fields (with the document type that would supply each), nil-in-source cells, unverified citations, conflicts, stale market data, unparsed documents, unverified rules and unsupported calculations.
- **PDF text.** Curly quotes, dashes and the rupee sign are converted to plain equivalents so the PDF never prints `?`.

---

## 9. Optional LLM features

Off by default; nothing leaves the machine unless enabled.

```bash
set IPO_LLM=anthropic & set ANTHROPIC_API_KEY=...           # Windows cmd
export IPO_LLM=anthropic ANTHROPIC_API_KEY=...              # macOS / Linux
# any OpenAI-compatible endpoint
export IPO_LLM=openai_compat LLM_API_KEY=... IPO_LLM_BASE_URL=https://... IPO_LLM_MODEL=...
```

| Use | Behaviour |
|---|---|
| **Extraction** | One call per RHP section (not per field), cross-checked against the deterministic parser; disagreement becomes a conflict. `IPO_LLM_EXTRACT=off` disables it |
| **Narrative** | Drafts sections such as company profile, strengths and risks. The model sees placeholder *names* and public context, **never values**; code fills the numbers. A guard rejects drafts that contain figures, magnitude words or investment-decision language, retries once, and otherwise leaves the section for a human |

Rules that hold regardless of settings:

- Only documents marked **public** are ever sent (RHP excerpts). The policy extract and exposure summary are confidential and never appear in any prompt.
- Every AI draft, accepted or rejected, is audit-logged as `ai_narrative`.
- `GET /llm/status` shows whether the LLM is enabled and which provider is configured (the key is never returned). Use a private / no-retention endpoint via `IPO_LLM_BASE_URL`.

---

## 10. OCR for scanned documents

A page with (almost) no text layer that contains an image, or whose text layer is control codes, is read with local OCR (RapidOCR). Page images never leave the machine, so the confidential policy extract can be read too.

- Pages are rendered at up to 300 dpi, capped at 2,400 px on the long side. Page numbers are the PDF's own, so citations and page images line up.
- OCR text is emitted one cell per line like a text layer, so the same row and pattern parsers work; digit-only tokens get the usual `O`→`0`, `l`→`1` repair; cited numbers are still checked against the OCR text.
- **Failure is explicit**, never an empty page: `OCRUnavailableError`, `OCRFailedError`, `LowOCRConfidenceError` (mean confidence below `IPO_OCR_MIN_CONFIDENCE`). They name the file and page.
- **Cache.** Raw OCR output is cached under `data/ocr_cache/` keyed by the sha256 of the rendered page image, so re-extracting the same scans is near-instant. The cache holds page text, so it is git-ignored.
- **Speed.** Dense and large-format pages take minutes each on CPU (the Tonbo pack's scanned pages took about 35 minutes the first time); later runs read the cache. Reviewers should check OCR-sourced values against the page image.

---

## 11. Configuration files

| File | Content |
|---|---|
| `config/mandatory_fields.yaml` | Field catalogue: aliases, units, periods, `rhp_section`, regex `patterns` (group 1 = value; a `[●]` capture means "not disclosed"), `na_patterns` ("does not apply"), per-document `sources:` |
| `config/field_coverage.yaml` | Maps the problem statement's mandatory-field categories to catalogue fields, or to a documented gap |
| `config/ic_note_template.yaml` | IC Note sections for mainboard and SME, including RHP context sections and placeholders |
| `config/ipo_types.yaml` | Per-IPO-type settings |
| `config/policy/rules.yaml` | Versioned policy rules, clause references, quotes, verification flags, policy checksum |
| `config/users.yaml` | Users, roles and password hashes (**git-ignored**; template in `users.example.yaml`) |

If the real RHP's contents titles differ from a field's `rhp_section` (for example "Our Business", "Risk Factors"), update them or the section comes back as not found.

---

## 12. Security, roles and confidential data

- **Roles.** analyst, reviewer, approver. Confidential fields are masked by role, as are results derived from the confidential exposure summary (utilisation, headroom, limits). When a case holds confidential data, generated files can only be downloaded by a cleared role (approver).
- **Secure mode (default, fails closed).** Login at `POST /auth/login`, then `Authorization: Bearer <token>`; `X-User` / `X-Role` headers are ignored. With no users file, login returns 503 and every protected endpoint returns 401.
- **Prototype limits.** Static users file, PBKDF2 hashes, in-memory sessions (8 h, lost on restart), login throttling (5 failures / 5 min). No SSO, MFA, password reset or per-case access control.
- **Case ids** are validated, paths must stay inside `data/cases/`, and creating a case whose id exists returns 409 and never overwrites.
- **Conflict observations** can only be set by reviewers and approvers; every update is audit-logged and a changed conflict reopens with its earlier resolution kept in history.
- **Not committed:** the bank's policy extract and exposure slide (the `usecase 2_IPO Working Note/` folder), `data/`, `config/users.yaml`, the demo case state and the sample documents. Keep API keys in the environment, not in files.

---

## 13. API reference

Interactive documentation: <http://localhost:8000/docs>. All `/cases/...` routes need authentication and are role-checked.

| Area | Endpoints |
|---|---|
| Auth | `GET /auth/mode`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` |
| Cases | `POST /cases`, `GET /cases`, `POST /cases/{id}/documents`, `GET /cases/{id}/documents` |
| Extraction | `POST /cases/{id}/extract` (synchronous), `POST /cases/{id}/extract/start` (background), `GET /cases/{id}/extract/status`, `POST /cases/{id}/extract/cancel` |
| Fields | `GET /cases/{id}/fields`, `POST /cases/{id}/fields/{name}/accept`, `/correct`, `/comment`, `/acknowledge-citation`, `GET /cases/{id}/fields/{name}/page-image` |
| Conflicts | `PUT /cases/{id}/observations`, `GET /cases/{id}/conflicts`, `POST /cases/{id}/conflicts/{field}/resolve` |
| Inputs | `PUT /cases/{id}/inputs`, `GET /cases/{id}/inputs`, `PUT /cases/{id}/exposure`, `PUT /cases/{id}/ratings`, `PUT /cases/{id}/anchor`, `PUT /cases/{id}/scenarios` |
| Analysis | `POST /cases/{id}/policy/run`, `GET /cases/{id}/metrics`, `GET /cases/{id}/exceptions` |
| Outputs | `POST /cases/{id}/generate`, `GET /cases/{id}/outputs`, `GET /cases/{id}/outputs/{name}?version=n` |
| Versions | `GET /cases/{id}/versions`, `GET /cases/{id}/versions/{n}/verify`, `GET /cases/{id}/diff?a=1&b=2`, `GET /cases/{id}/audit`, `POST /cases/{id}/approve` |
| LLM | `GET /llm/status` |

---

## 14. Testing and benchmark

### 14.1 Automated tests

```bash
python -m pytest -q
```

**390 tests pass** (2026-12-16). They cover calculations, policy, ingest, extraction, validation, review and audit, the API, the benchmark and the LLM wiring (with fakes). If pytest fails loading unrelated plugins in a crowded global environment, run `python -m pytest -q -p no:cacheprovider --disable-plugin-autoload`.

### 14.2 Benchmark harness

Scores the seven evaluation criteria on a case spec and writes `report.json` and `report.md`.

```bash
python -m app.benchmark.run benchmark/demo/spec.yaml     --out benchmark/out        # synthetic pack
python -m app.benchmark.run benchmark/uc2_pack/spec.yaml --out benchmark/out_uc2    # Tonbo UC2 pack (documents supplied separately)
python -m app.benchmark.run benchmark/demo/spec.yaml     --out benchmark/out_llm --llm   # with the LLMs (needs section 9 env)
python -m app.benchmark.coverage <spec.yaml> --out <dir>                            # per-field coverage report
```

Exit code 1 if a measured criterion misses its target; 2 if `--llm` is requested but not configured. A criterion with no inputs is reported **NOT MEASURED**, never counted as a pass.

### 14.3 Results on the Tonbo UC2 pack (no LLM)

| Criterion | Target | Result |
|---|---|---|
| Extraction accuracy | ≥ 95% | **100%** (30/30 gold fields) |
| Numerical accuracy | 100% | **100%** (14/14 metrics vs an independent exact-fraction recomputation; 6/6 hand-verified: PAT margin 13.75%, P/E lower band 74.87, mcap/sales 11.06x, ROCE 14.54 / 27.41 / 67.76%) |
| Source traceability | 100% | **100%** (273/273 facts) |
| Policy compliance | 100% | **100%** (10/10 checks, 0 missing-input leaks, 4/4 hand-verified: free float 21.2528%, bank holding 0.5935%, allotment ₹23.80 cr, 8,499,981 maximum shares) |
| Output completeness | ≥ 90% | **100%** (14 sections) |
| Productivity | ≥ 60% | **86.8%** saved against an **estimated** manual baseline of 240 min + 30 min review (assumptions; no analyst was timed); 1.8 min system compute |
| Usability and auditability | demonstrated | **100%** (6/6 scripted steps) |

Timing: 109 s end to end with a warm OCR cache; the first extraction of the scanned pages is much slower (section 10). The gold set (`benchmark/uc2_pack/gold.yaml`) combines the sample IPO Summary values with values verified by hand against the RHP and exchange documents; two sample values are deliberately excluded because the sample defines them differently (net worth 610.84 cr vs the RHP's 5,531.59 mn; promoter holding 18.58% incl. promoter group vs 17.43%). Full details: `benchmark/uc2_pack/RESULTS.md` and `benchmark/README.md`.

---

## 15. Repository layout

```
README.md                      this file
pyproject.toml                 package and dependency definition
IPO_Copilot_Submission_Description.md   submission write-up
IPO_Copilot_AUthority_UC2_Idea_Phase_v2.(pdf|pptx)   idea-phase deck
Tonbo_IPO_Gold_Dataset_Mapped_Fields.xlsx            gold dataset reference
app/
  api/         FastAPI application (routes, auth, role checks)
  core/        models, access control, verification helpers
  ingest/      document registry, PDF text and OCR parsing, snapshots
  extract/     section index, table / text-row parsers, multi-document patterns,
               anchor letter, exposure slide, rating, RHP lists and peer table, LLM client
  validate/    source hierarchy, conflicts, exception report
  calc/        financial metrics, periods, anchor analysis, provenance (lineage and trust)
  policy/      rules engine, rating logic, runner, verification against the policy text
  generate/    IPO Working (xlsx), IC Note (docx / pdf), narrative and its guard
  audit/       review session, versions, diff, audit export
  benchmark/   scoring harness, coverage, gold import
  pipeline.py  Case orchestration         store.py   JSON persistence
  jobs.py      background jobs            auth.py    users, hashing, sessions
  llm_factory.py, llm_openai_compat.py    optional LLM providers
config/        field catalogue, IC note template, policy rules, users template
frontend/      React + Vite UI (src/App.jsx, Inputs.jsx, Metrics.jsx, api.js ...)
scripts/       load_demo_case.py
benchmark/     demo (synthetic), uc2_pack (spec, gold, results), tonbo*, README
tests/         pytest suite
data/          cases and OCR cache (created at runtime, git-ignored, confidential)
```

---

## 16. Status and known limitations

**Done and verified:** the full pipeline from upload to approved, versioned outputs; extraction on the real Tonbo RHP and pack with deterministic rules only; policy engine with the verification gate; seven-criterion benchmark; 390 tests.

Known limitations (stated plainly):

- **Redacted policy.** Four rule lines (free float, single-issuer, annual IPO and capital-market-exposure limits) are blacked out in the supplied extract, and it states no policy version or date. Those rules are NOT VERIFIABLE until the unredacted clause is supplied; the overall policy result stays PARTIAL. The bank's net worth is in no document and must be entered under Bank parameters.
- **Sample-definition differences** are not errors: the sample P/B of 2.65x (comparison line only), net worth and promoter holding differ from the RHP's.
- **AIF / NBFC anchor allocations** stay MISSING: the anchor letter has no category column.
- **Interim figures** (three months to 30 Jun 2026) are "not annualised" and excluded from FY calculations.
- **Catalogue coverage.** Summary-financial statements are covered; segment, ratio and notes-level figures are not. `public_shareholding_post_issue` has no checkable gold value and is a critical gap until a reviewer enters it with an RHP page.
- **OCR** of small print is less reliable than a text layer; price-band advertisements are low quality; scanned pages are slow the first time.
- **Excel** formulas were checked with a Python evaluator, not opened in Excel.
- **LLM paths** have only been tested with fakes, never against a live API.
- **Authentication** is a prototype (no SSO / MFA, in-memory sessions); storage is unencrypted JSON. **Do not use with real data** until SSO and proper storage are added.
- The productivity baseline is an estimate, not a timed measurement.

---

## Deploying (Docker / AWS)

One image serves the API under `/api` and the built UI at `/` (`app/api/web.py`).

```bash
docker build -t ipo-copilot .
docker run -p 8000:8000 -v ipo_data:/app/data \
  -e GEMINI_API_KEY=... -e IPO_LLM=gemini ipo-copilot        # LLM optional
# put users.yaml (see config/users.example.yaml) in the volume as /app/data/users.yaml, then open http://localhost:8000
```

AWS: push the image to ECR and run it on a single EC2 instance (or ECS on EC2) with an EBS volume mounted at `/app/data`; 4 GB RAM or more if you will OCR scanned PDFs. Put it behind an ALB or Caddy/nginx with HTTPS (logins send passwords) and restrict the security group to your users. Keep **one** container and one worker: login sessions are in memory and cases are JSON files on the volume. Never set `IPO_AUTH_MODE=dev-insecure` on a public host. Pass API keys as environment variables or AWS Secrets Manager, never in the image. Back up the volume; it holds the confidential case data.

## 17. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Every API call returns 401, login returns 503 | Secure mode with no users file: create `config/users.yaml` (section 4.3) or, for a local demo only, set `IPO_AUTH_MODE=dev-insecure` |
| UI shows network errors | The API is not running on port 8000 (or the UI proxy is pointing elsewhere); start `uvicorn` from the repository root |
| "section not found" for a field | The RHP's contents title differs from the field's `rhp_section`; adjust `config/mandatory_fields.yaml` |
| Extraction fails naming a page (OCR error) | The page is unreadable or below the confidence threshold: supply a cleaner scan or lower `IPO_OCR_MIN_CONFIDENCE` knowingly; `pip install -e ".[ocr]"` if the engine is missing |
| Extraction seems stuck on scanned documents | It is running OCR (minutes per large page on CPU); progress shows in the status bar and the next run reads the cache |
| A metric shows "not calculated" | An input is missing; the reason names it. A `-` printed in the RHP stays MISSING until a reviewer enters 0 with a page citation |
| Download refused (403) | The case holds confidential exposure data; only a cleared role (approver) may download outputs |
| Approval refused | Open high/critical exceptions, an unacknowledged unverified citation, or stale outputs: regenerate and resolve the listed items |
| "Generate" returned the same version | Nothing changed since the last generation (by design); change an input or field to open a new version |
| pytest cannot load plugins | `python -m pytest -q -p no:cacheprovider --disable-plugin-autoload` |
| Excel-formula tests are skipped | `pip install -e ".[xlcheck]"` |
| Windows paths with spaces | Quote them, for example `"usecase 2_IPO Working Note/..."`, and use forward slashes in spec files |

---

## 18. Team, license and contributing

**Team AUthority**: _add names and roles here._

- **License:** _add a LICENSE file (for example MIT or Apache-2.0) and name it here._
- **Reporting a security problem:** _add a `SECURITY.md` with a contact address; until then, do not post real data in public issues._
- **Contributing:** issues and pull requests are welcome. Run `python -m pytest -q` before opening a pull request, and never commit anything from `data/`, `config/users.yaml` or the bank's documents (section 12).

> This is a prototype. **Do not use it with real data** until SSO and encrypted storage are added (section 16).
