import React, { useEffect, useState } from "react";

// Source conflicts: all values shown with source/page; the reviewer picks one, a rationale is required.
export default function Conflicts({ api, caseId, guard, refresh, tick }) {
  const [list, setList] = useState([]);
  const [pick, setPick] = useState({});
  const [why, setWhy] = useState({});
  const [errs, setErrs] = useState({});
  const load = () => api.conflicts(caseId).then(setList).catch(() => setList([]));
  useEffect(() => { if (caseId) load(); }, [caseId, tick]);

  const resolveConflict = (c) => {
    const e = {};
    if (pick[c.field] === undefined) e.pick = "Select one source value.";
    if (!(why[c.field] || "").trim()) e.why = "Rationale is required.";
    setErrs((prev) => ({ ...prev, [c.field]: e }));
    if (Object.keys(e).length > 0) return;

    guard(async () => {
      await api.resolve(caseId, c.field, pick[c.field], why[c.field].trim());
      setErrs((prev) => ({ ...prev, [c.field]: undefined }));
      await load();
      await refresh();
    }, "Conflict resolved");
  };

  if (!list.length) return <section><h3>Source conflicts</h3><p className="muted">None detected.</p></section>;
  return (
    <section>
      <h3>Source conflicts</h3>
      {list.map((c) => {
        const ce = errs[c.field] || {};
        return (
          <div key={c.field} className="conflict">
            <b>{c.field}</b>{" "}
            {c.resolved ? <span className="tag verified">Resolved</span> : <span className="tag conflict">Open</span>}
            {!c.resolved && <div className="muted" style={{ marginTop: 4 }}>Choose source value <span className="req">*</span></div>}
            {c.observations.map((o, i) => (
              <label key={i} className="obs">
                <input
                  type="radio"
                  name={c.field}
                  disabled={c.resolved}
                  checked={(pick[c.field] ?? -1) === i}
                  onChange={() => {
                    setPick({ ...pick, [c.field]: i });
                    if (ce.pick) setErrs((p) => ({ ...p, [c.field]: { ...ce, pick: undefined } }));
                  }}
                />
                {String(o.value)} — {o.label || o.source_type} [{o.doc_id}{o.page ? ` p${o.page}` : ""}]
                {o.doc_id === c.suggested && <em> (highest-ranked source, suggestion only)</em>}
              </label>
            ))}
            {ce.pick && <div className="field-err" role="alert">{ce.pick}</div>}
            {c.resolved ? (
              <p className="muted">Chosen {String(c.chosen.value)} [{c.chosen.doc_id}] by {c.reviewer}: {c.rationale}</p>
            ) : (
              <div style={{ marginTop: 8 }}>
                <div className="field">
                  <label htmlFor={`why-${c.field}`}>Rationale <span className="req">*</span></label>
                  <div className="row" style={{ marginBottom: 0 }}>
                    <input
                      id={`why-${c.field}`}
                      style={{ flex: 1 }}
                      className={ce.why ? "is-invalid" : ""}
                      placeholder="Explain why this source value is selected…"
                      value={why[c.field] || ""}
                      onChange={(e) => {
                        setWhy({ ...why, [c.field]: e.target.value });
                        if (ce.why) setErrs((p) => ({ ...p, [c.field]: { ...ce, why: undefined } }));
                      }}
                    />
                    <button className="primary" onClick={() => resolveConflict(c)}>
                      Resolve
                    </button>
                  </div>
                  {ce.why && <span className="field-err" role="alert">{ce.why}</span>}
                </div>
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}
