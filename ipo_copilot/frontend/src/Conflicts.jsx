import React, { useEffect, useState } from "react";

// Source conflicts: all values shown with source/page; the reviewer picks one, a rationale is required.
export default function Conflicts({ api, caseId, guard, refresh, tick }) {
  const [list, setList] = useState([]);
  const [pick, setPick] = useState({});
  const [why, setWhy] = useState({});
  const load = () => api.conflicts(caseId).then(setList).catch(() => setList([]));
  useEffect(() => { if (caseId) load(); }, [caseId, tick]);

  if (!list.length) return <section><h3>Source conflicts</h3><p className="muted">None detected.</p></section>;
  return (
    <section>
      <h3>Source conflicts</h3>
      {list.map((c) => (
        <div key={c.field} className="conflict">
          <b>{c.field}</b> {c.resolved ? <span className="tag verified">Resolved</span> : <span className="tag conflict">Open</span>}
          {c.observations.map((o, i) => (
            <label key={i} className="obs">
              <input type="radio" name={c.field} disabled={c.resolved} checked={(pick[c.field] ?? -1) === i}
                onChange={() => setPick({ ...pick, [c.field]: i })} />
              {String(o.value)} — {o.label || o.source_type} [{o.doc_id}{o.page ? ` p${o.page}` : ""}]
              {o.doc_id === c.suggested && <em> (highest-ranked source, suggestion only)</em>}
            </label>
          ))}
          {c.resolved ? (
            <p className="muted">Chosen {String(c.chosen.value)} [{c.chosen.doc_id}] by {c.reviewer}: {c.rationale}</p>
          ) : (
            <>
              <input placeholder="Rationale (required)" value={why[c.field] || ""} onChange={(e) => setWhy({ ...why, [c.field]: e.target.value })} />
              <button disabled={pick[c.field] === undefined || !(why[c.field] || "").trim()}
                onClick={() => guard(async () => { await api.resolve(caseId, c.field, pick[c.field], why[c.field]); await load(); await refresh(); }, "Conflict resolved")}>
                Resolve
              </button>
            </>
          )}
        </div>
      ))}
    </section>
  );
}
