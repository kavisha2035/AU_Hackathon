import React, { useEffect, useState } from "react";

const PCT = new Set(["ebitda_margin", "pat_margin", "revenue_growth", "pat_growth", "roe", "roce"]);
// Calculated metrics with their source status and lineage: every input -> extracted field -> document and page.
export default function Metrics({ api, caseId, tick }) {
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(null);
  useEffect(() => {
    if (caseId) api.metrics(caseId).then(setRows).catch(() => setRows([]));
  }, [caseId, tick]); // eslint-disable-line react-hooks/exhaustive-deps
  const tag = (s) => (s === "verified" ? "verified" : s === "unverified" ? "low_confidence" : "missing");
  const show = (s) => ({ verified: "Verified", unverified: "Unverified", not_calculated: "Not calculated", missing: "Missing" }[s] || s || "—");
  return (
    <section className="scroll-panel">
      <h3><span>Calculated metrics &amp; lineage</span><span className="muted">{rows.filter((r) => r.result !== null).length} of {rows.length} calculated</span></h3>
      {rows.length === 0 ? <p className="muted">Run extraction to see calculations.</p> : (
        <table>
          <thead><tr><th>Metric</th><th>Result</th><th>Status</th><th>Why / inputs</th></tr></thead>
          <tbody>
            {rows.map((m) => (
              <React.Fragment key={m.metric}>
                <tr className="clickable" onClick={() => setOpen(open === m.metric ? null : m.metric)}>
                  <td>{m.metric === "pe" ? "pe (upper band)" : m.metric}</td>
                  <td>{m.result === null ? "—" : PCT.has(m.metric) ? `${(Number(m.result) * 100).toLocaleString(undefined, { maximumFractionDigits: 2 })}%` : Number(m.result).toLocaleString(undefined, { maximumFractionDigits: 4 })}{m.result !== null && !PCT.has(m.metric) && m.unit && m.unit !== "ratio" ? ` ${m.unit}` : ""}</td>
                  <td><span className={"tag " + tag(m.status)}>{show(m.status)}</span></td>
                  <td className="muted">{m.reason || (open === m.metric ? "" : "click for sources")}</td>
                </tr>
                {open === m.metric && (
                  <tr><td colSpan={4}>
                    {Object.entries(m.lineage || {}).map(([k, info]) => (
                      <div key={k} className="muted">
                        <b>{k}</b> ({info.status}):{" "}
                        {info.fields.length === 0 ? "no extracted field is mapped to this input" :
                          info.fields.map((f) => `${f.field} ← ${f.doc_id ? `${f.doc_id} p${f.page ?? "?"}` : "not found"}${f.period_months ? ` · ${f.period_months}M` : ""}`).join(" + ")}
                      </div>
                    ))}
                  </td></tr>
                )}
              </React.Fragment>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
