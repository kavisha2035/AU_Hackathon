IPO Copilot (Team AUthority, UC2)

IPO Copilot drafts the first version of an IPO appraisal for AU Bank's DCM team. Every decision stays with a human: the system never makes or executes an investment decision.

CORE PRINCIPLE: AI extracts, code decides, humans approve.
- An LLM and table parsers read the public documents: the RHP, the anchor letter, NSE snapshots and the price-band ads. Scanned pages go through OCR.
- A deterministic engine runs every calculation and policy check on unrounded values. The LLM never does arithmetic, applies a policy or sees internal data.
- Reviewers enter bid scenarios, resolve conflicts, correct values and approve. Source data is never overwritten, and the recommendation fields are left for the human.

PIPELINE: Ingest, Parse/OCR, Index and extract, Validate, Calculate, Policy check, Generate, Review and audit.

WHAT MAKES IT RELIABLE
1. RHP section index: the 554-page RHP is not sent to the LLM whole. We index its table of contents and map each mandatory field to its section, for example Basic Terms of the Offer, Capital Structure, Objects of the Offer, Basis for Offer Price and Restated Financial Information. Extraction runs only on those pages.
2. Citation verification: code checks that each extracted value actually appears on the page it cites. Commas, ₹, lakh and crore are normalised first. If the check fails, the field is marked low-confidence and the reviewer sees the page image.
3. No LLM-written numbers: the LLM writes narrative with placeholders such as {revenue_fy26}, and code fills them from verified records. A number guard rejects any figure in the narrative that does not match a record.
4. Policy version lock: each rule set stores the checksum of the policy extract it was encoded from, and a human verifies the rules once, clause by clause. If the checksum does not match, or a rule is unverified, the automated conclusion is blocked.

KEY FEATURES
1. Field extraction with proof: each value is stored with its unit, period, source file, page, excerpt, confidence and validation status. The table parser and the LLM extract independently, and any mismatch becomes an exception. Missing mandatory fields are flagged critical or non-critical and are never fabricated.
2. Source validation: we apply the source hierarchy: the RHP, then exchange, issuer and lead-manager filings, the anchor filing, the Investment Policy, approved snapshots and previous notes. Previous notes count for format only. Conflicts are never resolved silently. The checks include:
   - price band: RHP vs the scanned ads vs NSE
   - anchor allocation: the letter vs NSE post-anchor data
   - post-issue shares
   The reviewer picks the value, and the system records the rationale, source and timestamp. Market snapshots older than a configurable threshold (default 24 hours) are flagged as stale.
3. Bid scenarios and limits: limits can only be tested against an amount, so the reviewer enters one or more proposed bid amounts. Existing exposure comes from the Capital Market Exposure summary as on 30-Sep-2026. For each scenario, the engine computes utilisation and headroom for:
   - the issuer limit
   - the annual IPO limit
   - the capital market exposure limit
   - the ₹50 crore industry/group limit
4. Policy engine: the seven mandatory checks are held as configurable rules with clause references. Each one returns pass, fail, conditional or manual review, and a missing input always gives manual review, never pass.
   - Post-issue market cap is tested at both ends of the price band.
   - Bank holding below 1% is tested for each bid scenario.
   - The credit-rating rule first maps which rating applies (issuer or bank facility).
   - The 5% stop-loss cannot pass or fail before listing, so it is reported as a trigger price (issue price × 0.95) with the status "monitoring".
5. Data privacy: only public documents go to the LLM, through a private endpoint with no data retention. The policy extract and exposure data never appear in a prompt; they feed only the rules config and the deterministic engine. Access is role-based (analyst, reviewer, approver) by confidentiality level, and confidential figures are masked.
6. Outputs: the IPO Working (Excel, with live formulas), the IC Note draft (Word/PDF), an exception report and an audit trail. All four come from reusable templates; for Mainboard and SME IPOs, config sets the platform, lot size, thresholds and sections. Every item is labelled as extracted fact, system calculation or AI narrative. The anchor analysis covers:
   - top-10 anchor share
   - split between mutual funds, foreign investors and insurers
   - anchor share of the QIB portion
   - 30-day and 90-day lock-in split
7. Reviewer workflow: a single screen shows the value, the source page image and the decision buttons (Accept, Correct with a required reason, Comment). It also holds the exceptions queue, version history, approval status and an exportable audit log of original and revised values, reviewer, rationale, timestamp and version.

EVALUATION PLAN (on Tonbo Imaging):
- Extraction accuracy: 95%+ against a hand-labelled gold set of mandatory fields.
- Numerical accuracy: 100%, with every formula recomputed and compared to the sample IPO Working.
- Source traceability: 100%, by an automated check that every material fact has a file, a page and a passing citation check.
- Policy compliance: all seven checks and all limits return a status.
- Output completeness: 90%+ of IC note sections populated.
- Productivity: 60%+ reduction, measured as manual first-draft time vs system time including review.

STACK: Python/FastAPI, PyMuPDF, pdfplumber and Camelot, PaddleOCR, an LLM with structured JSON output, Postgres, openpyxl and python-docx, and a React reviewer interface.

Reference case: Tonbo Imaging India Limited.
