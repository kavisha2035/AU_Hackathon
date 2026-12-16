import React, { useEffect, useState } from "react";

// Version diff between two frozen snapshots, and downloads of the latest generated outputs.
export default function Versions({ api, caseId, versions, guard, tick }) {
  const snaps = versions?.snapshots || [];
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [rows, setRows] = useState(null);
  const [files, setFiles] = useState([]);
  const [diffErr, setDiffErr] = useState("");
  const [fv, setFv] = useState("");               // version whose files are listed ("" = latest)

  useEffect(() => {
    setA("");
    setB("");
    setRows(null);
    setDiffErr("");
  }, [caseId]);

  useEffect(() => { setFv(""); }, [caseId]);
  useEffect(() => {
    if (!caseId) return;
    const per = versions?.outputs?.[fv];
    if (fv && per) setFiles(per); else api.outputs(caseId).then(setFiles).catch(() => setFiles([]));
  }, [caseId, tick, fv]); // eslint-disable-line react-hooks/exhaustive-deps
  const withFiles = Object.keys(versions?.outputs || {}).map(Number).sort((x, y) => x - y);

  const compare = () => {
    if (!a || !b) { setDiffErr("Select both versions to compare."); return; }
    if (a === b) { setDiffErr("Select two different versions."); return; }
    setDiffErr("");
    guard(async () => setRows(await api.diff(caseId, +a, +b)));
  };

  return (
    <section>
      <h3>Version diff and downloads</h3>
      {snaps.length < 2 ? <p className="muted">Each regeneration freezes a new version; generate at least two to compare.</p> : (
        <>
          <div className="row">
            <select aria-label="base version" className={diffErr && !a ? "is-invalid" : ""} value={a} onChange={(e) => { setA(e.target.value); setDiffErr(""); }}>
              <option value="">Select version…</option>
              {snaps.map((v) => <option key={v} value={v}>v{v}</option>)}
            </select>
            →
            <select aria-label="target version" className={diffErr && !b ? "is-invalid" : ""} value={b} onChange={(e) => { setB(e.target.value); setDiffErr(""); }}>
              <option value="">Select version…</option>
              {snaps.map((v) => <option key={v} value={v}>v{v}</option>)}
            </select>
            <button className="primary" onClick={compare}>Compare</button>
          </div>
          {diffErr && <div className="field-err" role="alert" style={{ marginBottom: 8 }}>{diffErr}</div>}
        </>
      )}
      {versions?.outputs_status?.stale && (
        <p className="err" role="alert">Generated files are stale: they were produced for v{versions.outputs_status.outputs_version ?? "none"}, but the case is at v{versions.outputs_status.current_version}. Regenerate before approving.</p>
      )}
      {(versions?.tampered || []).length > 0 && (
        <p className="err" role="alert">Integrity check failed: the stored snapshot of v{versions.tampered.join(", v")} no longer matches its hash.</p>
      )}
      {(versions?.history || []).length > 0 && (
        <table><thead><tr><th>Version</th><th>State</th><th>Frozen by</th><th>Approved by</th></tr></thead>
          <tbody>{versions.history.map((h) => <tr key={h.version}><td>v{h.version}</td><td>{h.state.replace("_", " ")}</td>
            <td>{h.by || "—"}</td><td>{(h.approved_by || []).join(", ") || "—"}</td></tr>)}</tbody></table>
      )}
      {rows && (rows.length === 0 ? <p className="muted">No differences.</p> : (
        <table><thead><tr><th>Field / metric</th><th>v{a}</th><th>v{b}</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.field}><td>{r.field}</td>
              <td>{String(r.before ?? "—")}{r.status_before ? ` (${r.status_before})` : ""}</td>
              <td>{String(r.after ?? "—")}{r.status_after ? ` (${r.status_after})` : ""}</td></tr>
          ))}</tbody></table>
      ))}
      <h4>Outputs</h4>
      {withFiles.length > 0 && (
        <div className="row">
          <select aria-label="outputs version" value={fv} onChange={(e) => setFv(e.target.value)}>
            <option value="">Latest</option>
            {withFiles.map((v) => <option key={v} value={v}>v{v}</option>)}
          </select>
        </div>
      )}
      {files.length === 0 ? <p className="muted">Regenerate outputs first.</p> :
        <div className="btns">{files.map((f) => <button key={f} onClick={() => guard(() => api.downloadFile(caseId, f, fv))}>{f}</button>)}</div>}
    </section>
  );
}
