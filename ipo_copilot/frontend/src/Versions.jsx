import React, { useEffect, useState } from "react";

// Version diff between two frozen snapshots, and downloads of the latest generated outputs.
export default function Versions({ api, caseId, versions, guard, tick }) {
  const snaps = versions?.snapshots || [];
  const [a, setA] = useState(null);
  const [b, setB] = useState(null);
  const [rows, setRows] = useState(null);
  const [files, setFiles] = useState([]);
  useEffect(() => { if (snaps.length >= 2) { setA(snaps[snaps.length - 2]); setB(snaps[snaps.length - 1]); } }, [snaps.join(",")]);
  useEffect(() => { if (caseId) api.outputs(caseId).then(setFiles).catch(() => setFiles([])); }, [caseId, tick]);

  return (
    <section>
      <h3>Version diff and downloads</h3>
      {snaps.length < 2 ? <p className="muted">Generate at least two versions to compare.</p> : (
        <div className="row">
          <select value={a ?? ""} onChange={(e) => setA(+e.target.value)}>{snaps.map((v) => <option key={v}>{v}</option>)}</select>
          →
          <select value={b ?? ""} onChange={(e) => setB(+e.target.value)}>{snaps.map((v) => <option key={v}>{v}</option>)}</select>
          <button onClick={() => guard(async () => setRows(await api.diff(caseId, a, b)))}>Compare</button>
        </div>
      )}
      {(versions?.history || []).length > 0 && (
        <table><thead><tr><th>Version</th><th>State</th><th>Frozen by</th><th>Approved by</th></tr></thead>
          <tbody>{versions.history.map((h) => <tr key={h.version}><td>v{h.version}</td><td>{h.state.replace("_", " ")}</td>
            <td>{h.by || "—"}</td><td>{(h.approved_by || []).join(", ") || "—"}</td></tr>)}</tbody></table>
      )}
      {rows && (rows.length === 0 ? <p className="muted">No differences.</p> : (
        <table><thead><tr><th>Field</th><th>v{a}</th><th>v{b}</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.field}><td>{r.field}</td><td>{String(r.before)}</td><td>{String(r.after)}</td></tr>)}</tbody></table>
      ))}
      <h4>Latest outputs</h4>
      {files.length === 0 ? <p className="muted">Regenerate outputs first.</p> :
        <div className="btns">{files.map((f) => <button key={f} onClick={() => guard(() => api.downloadFile(caseId, f))}>{f}</button>)}</div>}
    </section>
  );
}
