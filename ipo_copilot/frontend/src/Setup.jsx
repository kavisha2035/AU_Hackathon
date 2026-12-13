import React, { useCallback, useEffect, useRef, useState } from "react";

const TYPES = [
  "rhp",
  "prospectus",
  "price_band_ad",
  "basis_for_offer_price",
  "basis_of_allotment",
  "post_offer_report",
  "anchor_letter",
  "policy_extract",
  "exposure_summary",
  "market_snapshot",
  "rating_rationale",
  "template",
];

// Upload and register documents for the active case, then run extraction.
export default function Setup({ api, caseId, guard, refresh }) {
  const [docType, setDocType] = useState("");
  const [owner, setOwner] = useState("");
  const [retrieved, setRetrieved] = useState("");
  const [docVersion, setDocVersion] = useState("");
  const [file, setFile] = useState(null);
  const [docs, setDocs] = useState([]);
  const [docErrs, setDocErrs] = useState({});
  const fileRef = useRef(null);
  // Extraction runs as a background job on the server; this polls its real counters (pages read, fields done).
  const [job, setJob] = useState(null);
  const timer = useRef(null);
  const stopPoll = useCallback(() => {
    if (timer.current) { clearInterval(timer.current); timer.current = null; }
  }, []);

  const finish = useCallback(async (j) => {
    stopPoll();
    if (j.state === "succeeded") {
      await refresh();
      guard(async () => {}, `Extraction finished: ${j.fields} fields in ${j.elapsed_s}s`);
    } else if (j.state === "cancelled") {
      guard(async () => {}, "Extraction cancelled. Nothing was changed.");
    } else {
      guard(async () => { throw new Error(j.error || "Extraction failed"); });
    }
  }, [guard, refresh, stopPoll]);

  const poll = useCallback((id) => {
    stopPoll();
    timer.current = setInterval(async () => {
      try {
        const j = await api.extractStatus(id);
        setJob(j);
        if (j.state !== "running") { setJob(null); await finish(j); }
      } catch (e) {
        stopPoll();
        setJob(null);
        guard(async () => { throw e; });
      }
    }, 500);
  }, [api, finish, guard, stopPoll]);

  const start = () => guard(async () => {
    const j = await api.startExtract(caseId);
    setJob(j);
    poll(caseId);
  });
  const cancel = () => guard(async () => { await api.cancelExtract(caseId); });

  useEffect(() => {
    stopPoll();
    setJob(null);
    setDocErrs({});
    if (!caseId) { setDocs([]); return undefined; }
    api.documents(caseId).then(setDocs).catch(() => setDocs([]));
    api.extractStatus(caseId).then((j) => { if (j.state === "running") { setJob(j); poll(caseId); } }).catch(() => {});
    return stopPoll;
  }, [caseId, api]); // eslint-disable-line react-hooks/exhaustive-deps

  const running = job && job.state === "running";

  const upload = () => {
    const errs = {};
    if (!docType) errs.docType = "Document type is required.";
    if (!owner.trim()) errs.owner = "Source owner is required.";
    if (docType === "market_snapshot" && !retrieved) errs.retrieved = "Retrieval timestamp is required for market snapshots.";
    if (!file) errs.file = "Please select a document file to upload.";
    setDocErrs(errs);
    if (Object.keys(errs).length > 0) return;

    guard(async () => {
      const f = new FormData();
      f.append("doc_type", docType);
      f.append("source_owner", owner.trim());
      f.append("file", file);
      if (docVersion.trim()) f.append("version", docVersion.trim());
      if (docType === "market_snapshot") f.append("retrieved_at", new Date(retrieved).toISOString());
      const d = await api.upload(caseId, f);
      setDocs((x) => [...x, d]);
      setFile(null);
      if (fileRef.current) fileRef.current.value = "";
      setDocType("");
      setOwner("");
      setRetrieved("");
      setDocVersion("");
      setDocErrs({});
    }, "Uploaded and registered");
  };

  return (
    <section>
      <div className="card-head">
        <h3>Document ingestion &amp; extraction</h3>
        <p className="card-sub">Register source documents for <b>{caseId}</b> and run extraction.</p>
      </div>

      <div className="form-grid">
        <div className="field">
          <label htmlFor="doc-type">Document Type <span className="req" aria-hidden="true">*</span></label>
          <select
            id="doc-type"
            className={docErrs.docType ? "is-invalid" : ""}
            value={docType}
            onChange={(e) => { setDocType(e.target.value); setDocErrs((x) => ({ ...x, docType: undefined, retrieved: undefined })); }}
          >
            <option value="">Select document type…</option>
            {TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
          {docErrs.docType && <span className="field-err" role="alert">{docErrs.docType}</span>}
        </div>
        <div className="field">
          <label htmlFor="source-owner">Source Owner <span className="req" aria-hidden="true">*</span></label>
          <input
            id="source-owner"
            className={docErrs.owner ? "is-invalid" : ""}
            placeholder="e.g. BRLM / NSE / AU Bank"
            value={owner}
            onChange={(e) => { setOwner(e.target.value); if (docErrs.owner) setDocErrs((x) => ({ ...x, owner: undefined })); }}
          />
          {docErrs.owner && <span className="field-err" role="alert">{docErrs.owner}</span>}
        </div>
        <div className="field span-2">
          <label htmlFor="doc-version">Document version / date (optional)</label>
          <input id="doc-version" placeholder="e.g. RHP dated 2026-06-01" value={docVersion} onChange={(e) => setDocVersion(e.target.value)} />
        </div>
        {docType === "market_snapshot" && (
          <div className="field span-2">
            <label htmlFor="retrieved-at">Snapshot Retrieval Timestamp <span className="req" aria-hidden="true">*</span></label>
            <input
              id="retrieved-at"
              type="datetime-local"
              aria-label="retrieved at"
              className={docErrs.retrieved ? "is-invalid" : ""}
              value={retrieved}
              onChange={(e) => { setRetrieved(e.target.value); if (docErrs.retrieved) setDocErrs((x) => ({ ...x, retrieved: undefined })); }}
            />
            {docErrs.retrieved && <span className="field-err" role="alert">{docErrs.retrieved}</span>}
          </div>
        )}
        <div className="field span-2">
          <label htmlFor="doc-file">Document File <span className="req" aria-hidden="true">*</span></label>
          <div className={`file-box ${docErrs.file ? "is-invalid" : ""}`}>
            <input
              id="doc-file"
              ref={fileRef}
              type="file"
              onChange={(e) => { setFile(e.target.files[0] || null); if (docErrs.file) setDocErrs((x) => ({ ...x, file: undefined })); }}
            />
            {file && <span className="muted">{Math.round(file.size / 1024)} KB</span>}
          </div>
          {docErrs.file && <span className="field-err" role="alert">{docErrs.file}</span>}
        </div>
      </div>

      <div className="btns">
        <button onClick={upload}>Upload &amp; Register</button>
        <button
          className="primary"
          disabled={running}
          aria-busy={running ? "true" : "false"}
          onClick={start}
        >
          {running ? "Extracting…" : "Extract"}
        </button>
        {running && <button className="danger" onClick={cancel}>Stop</button>}
      </div>

      {running && (
        <div className="progress" role="status" aria-live="polite" data-testid="extract-progress">
          <progress max="100" value={job.percent} aria-label="Extraction progress" />
          <span>
            {job.percent}% · {job.stage_label}
            {job.total ? ` (${job.done}/${job.total})` : ""} · {Math.round(job.elapsed_s)}s elapsed
          </span>
        </div>
      )}

      {docs.length > 0 && (
        <div style={{ marginTop: 14 }}>
          <div className="section-label">Registered Documents ({docs.length})</div>
          <table>
            <thead>
              <tr><th>ID</th><th>Type</th><th>File</th><th>Version</th><th>Confidentiality</th><th>Checksum</th></tr>
            </thead>
            <tbody>
              {docs.map((d) => (
                <tr key={d.doc_id}>
                  <td className="mono">{d.doc_id}</td>
                  <td>{d.doc_type}</td>
                  <td>{d.file_name}</td>
                  <td>{d.version || "—"}</td>
                  <td>
                    <span className={`tag ${d.confidentiality === "public" ? "verified" : "low_confidence"}`}>
                      {d.confidentiality}
                    </span>
                  </td>
                  <td className="mono" title={d.checksum}>{d.checksum.slice(0, 12)}…</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
