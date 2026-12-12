import React, { useCallback, useEffect, useRef, useState } from "react";

const TYPES = ["rhp", "prospectus", "price_band_ad", "basis_for_offer_price", "basis_of_allotment", "post_offer_report", "anchor_letter", "policy_extract", "exposure_summary", "market_snapshot", "rating_rationale", "template"];

// Create case, upload documents, run extraction.
export default function Setup({ api, caseId, onCase, guard, refresh }) {
  const [newId, setNewId] = useState("");
  const [ipoType, setIpoType] = useState("mainboard");
  const [docType, setDocType] = useState("rhp");
  const [owner, setOwner] = useState("");
  const [retrieved, setRetrieved] = useState("");
  const [file, setFile] = useState(null);
  const [docs, setDocs] = useState([]);
  // Extraction runs as a background job on the server; this polls its real counters (pages read, fields done).
  const [job, setJob] = useState(null);          // null = idle; else the server's status object
  const timer = useRef(null);
  const stopPoll = useCallback(() => { if (timer.current) { clearInterval(timer.current); timer.current = null; } }, []);

  const finish = useCallback(async (j) => {
    stopPoll();
    if (j.state === "succeeded") { await refresh(); guard(async () => {}, `Extraction finished: ${j.fields} fields in ${j.elapsed_s}s`); }
    else if (j.state === "cancelled") guard(async () => {}, "Extraction cancelled. Nothing was changed.");
    else guard(async () => { throw new Error(j.error || "Extraction failed"); });
  }, [guard, refresh, stopPoll]);

  const poll = useCallback((id) => {
    stopPoll();
    timer.current = setInterval(async () => {
      try {
        const j = await api.extractStatus(id);
        setJob(j);
        if (j.state !== "running") { setJob(null); await finish(j); }
      } catch (e) { stopPoll(); setJob(null); guard(async () => { throw e; }); }
    }, 500);
  }, [api, finish, guard, stopPoll]);

  const start = () => guard(async () => {
    const j = await api.startExtract(caseId);
    setJob(j); poll(caseId);
  });
  const cancel = () => guard(async () => { await api.cancelExtract(caseId); });
  // a reload (or another tab) during a run: pick the running job back up
  useEffect(() => {
    stopPoll(); setJob(null);
    if (!caseId) return undefined;
    api.extractStatus(caseId).then((j) => { if (j.state === "running") { setJob(j); poll(caseId); } }).catch(() => {});
    return stopPoll;
  }, [caseId, api]); // eslint-disable-line react-hooks/exhaustive-deps
  const running = job && job.state === "running";

  const upload = () => guard(async () => {
    const f = new FormData();
    f.append("doc_type", docType); f.append("source_owner", owner); f.append("file", file);
    if (docType === "market_snapshot") f.append("retrieved_at", new Date(retrieved).toISOString());
    const d = await api.upload(caseId, f);
    setDocs((x) => [...x, d]); setFile(null);
  }, "Uploaded and registered");

  return (
    <section>
      <h3>Case setup</h3>
      <div className="row">
        <input placeholder="new case id" value={newId} onChange={(e) => setNewId(e.target.value)} />
        <select value={ipoType} onChange={(e) => setIpoType(e.target.value)}><option>mainboard</option><option>sme</option></select>
        <button disabled={!newId.trim()} onClick={() => guard(async () => { await api.createCase(newId.trim(), ipoType); onCase(newId.trim()); setNewId(""); }, "Case created")}>Create</button>
      </div>
      {caseId && (
        <>
          <div className="row">
            <select value={docType} onChange={(e) => setDocType(e.target.value)}>{TYPES.map((t) => <option key={t}>{t}</option>)}</select>
            <input placeholder="source owner" value={owner} onChange={(e) => setOwner(e.target.value)} />
            {docType === "market_snapshot" && <input type="datetime-local" aria-label="retrieved at" value={retrieved} onChange={(e) => setRetrieved(e.target.value)} />}
          </div>
          <div className="row">
            <input type="file" onChange={(e) => setFile(e.target.files[0] || null)} />
            <button disabled={!file || !owner.trim() || (docType === "market_snapshot" && !retrieved)} onClick={upload}>Upload</button>
            <button disabled={running} aria-busy={running ? "true" : "false"} onClick={start}>{running ? "Extracting…" : "Extract"}</button>
            {running && <button onClick={cancel}>Stop</button>}
          </div>
          {running && (
            <div className="progress" role="status" aria-live="polite" data-testid="extract-progress">
              <progress max="100" value={job.percent} aria-label="Extraction progress" />
              <span> {job.percent}% · {job.stage_label}{job.total ? ` (${job.done}/${job.total})` : ""} · {Math.round(job.elapsed_s)}s elapsed</span>
            </div>
          )}
          {docs.length > 0 && (
            <table><thead><tr><th>ID</th><th>File</th><th>Confidentiality</th><th>Checksum</th></tr></thead>
              <tbody>{docs.map((d) => <tr key={d.doc_id}><td>{d.doc_id}</td><td>{d.file_name}</td><td>{d.confidentiality}</td><td title={d.checksum}>{d.checksum.slice(0, 15)}…</td></tr>)}</tbody></table>
          )}
        </>
      )}
    </section>
  );
}
