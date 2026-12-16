# Benchmark harness

    python -m app.benchmark.run benchmark/demo/spec.yaml --out benchmark/out [--manual-minutes N --review-minutes N]

Scores the 7 UC2 evaluation criteria and writes `report.json` and `report.md`. Exit code 1 if any *measured*
criterion misses its target; criteria that cannot be measured with the supplied data show NOT MEASURED and are
excluded from the weighted score (never counted as a pass).

| Criterion (weight) | Target | How it is measured |
|---|---|---|
| Extraction accuracy (20) | >= 95% | field-level match vs hand-labelled gold set (`gold.yaml`; null = expected missing) |
| Numerical accuracy (20) | 100% | every metric vs an independent exact-fraction recomputation, and vs the bank's sample IPO Working cells (`sample_working`) |
| Source traceability (15) | 100% | each valued field has file + page and passes the citation check; each metric has formula + named inputs |
| Policy compliance (15) | 100% | all 7 checks + limits return a status per scenario; blanking any input never yields PASS (mutation test) |
| Output completeness (10) | >= 90% | IC note sections populated; with `sample_ic_note`, also lists sample headings missing from our template |
| Productivity (10) | >= 60% | `baseline: {manual_minutes, review_minutes, measured_by, measured_on}` in the spec (or --manual-minutes / --review-minutes): a person-timed manual draft vs system compute time + timed review. Minutes with no recorded author and date are treated as placeholders and reported NOT MEASURED |
| Usability and auditability (10) | demonstrated | scripted correct -> approve -> regenerate -> diff -> audit export on a scratch session |

## Running on Tonbo
1. Put the pack next to a copy of `demo/spec.yaml` and list each document (`path`, `doc_type`, optional `confidentiality`,
   `retrieved_at` for snapshots).
2. Hand-label `gold.yaml` from the real RHP (value + page per mandatory field).
3. Fill `fin_inputs`, `policy_inputs`, `exposure`, `ratings`, `scenarios` from the pack (no parsers exist for these yet).
4. Point `sample_working.cells` at the sample workbook cells for each metric, and `sample_ic_note` at the sample Word note.
   The sample must have been saved by Excel so formula cells carry cached values.
5. Measure the analyst's manual first-draft time and the reviewer's time on the system draft; pass them in.

`demo/` is a SYNTHETIC pack (not Tonbo) used to prove the harness runs and can fail.

## Measuring with the LLMs

    set IPO_LLM=anthropic & set ANTHROPIC_API_KEY=... & set IPO_LLM_BASE_URL=<private endpoint>
    python -m app.benchmark.run benchmark/demo/spec.yaml --out benchmark/out_llm --llm

`--llm` runs the extraction LLM and the narrative LLM (public documents only). If the env is not configured it
exits 2 and writes nothing, so a "with LLM" report is never really a no-LLM one. `report.json`/`report.md` record the
mode. Run both modes on the real pack and compare; the no-LLM run is the deterministic floor.
Narrative is drafted once for scoring and timed inside the productivity figure; the written files stay deterministic.
