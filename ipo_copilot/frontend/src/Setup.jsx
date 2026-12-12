import React, { useState } from "react";

const TYPES = ["rhp", "anchor_letter", "policy_extract", "exposure_summary", "market_snapshot", "price_band_ad", "rating_rationale", "template"];

// Create case, upload documents, run extraction.
export default function Setup({ api, caseId, onCase, guard, refresh }) {
  const [newId, setNewId] = useState("");
  const [ipoType, setIpoType] = useState("mainboard");
  const [docType, setDocType] = useState("rhp");
  const [owner, setOwner] = useState("");
  const [retrieved, setRetrieved] = useState("");
  const [file, setFile] = useState(null);
  const [docs, setDocs] = useState([]);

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
            <button onClick={() => guard(async () => { const r = await api.extract(caseId); await refresh(); return r; }, "Extraction finished")}>Extract</button>
          </div>
          {docs.length > 0 && (
            <table><thead><tr><th>ID</th><th>File</th><th>Confidentiality</th><th>Checksum</th></tr></thead>
              <tbody>{docs.map((d) => <tr key={d.doc_id}><td>{d.doc_id}</td><td>{d.file_name}</td><td>{d.confidentiality}</td><td title={d.checksum}>{d.checksum.slice(0, 15)}…</td></tr>)}</tbody></table>
          )}
        </>
      )}
    </section>
  );
}
