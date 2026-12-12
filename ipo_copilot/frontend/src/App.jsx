import React, { useEffect, useMemo, useState, useCallback } from "react";
import { makeApi, authMode, login, logout } from "./api.js";
import Setup from "./Setup.jsx";
import Conflicts from "./Conflicts.jsx";
import Versions from "./Versions.jsx";

const STATUS = {
  verified: "Verified", low_confidence: "Low conf.", conflict: "Conflict", missing: "Missing", corrected: "Corrected", not_applicable: "N/A (per RHP)",
};
const label = (s) => STATUS[s] || s;

// Auth gate: in secure mode the user must sign in; the role is whatever the server's user record says.
export default function App() {
  const [mode, setMode] = useState(null);
  const [session, setSession] = useState(() => { try { return JSON.parse(sessionStorage.getItem("ipo_session")); } catch { return null; } });
  useEffect(() => { authMode().then(setMode); }, []);
  const end = useCallback(() => { sessionStorage.removeItem("ipo_session"); setSession(null); }, []);
  useEffect(() => { makeApi.onUnauthorized = end; return () => { makeApi.onUnauthorized = null; }; }, [end]);
  if (!mode) return <div className="msg">Loading…</div>;
  if (mode.mode === "dev-insecure") return <Workspace insecure />;
  if (!session) return <Login configured={mode.configured} onDone={(s) => { sessionStorage.setItem("ipo_session", JSON.stringify(s)); setSession(s); }} />;
  return <Workspace session={session} onLogout={() => { logout(session.token); end(); }} />;
}

function Login({ configured, onDone }) {
  const [u, setU] = useState(""); const [p, setP] = useState(""); const [err, setErr] = useState("");
  const submit = async (e) => {
    e.preventDefault(); setErr("");
    try { const r = await login(u, p); onDone({ token: r.token, user: r.username, role: r.role }); } catch (x) { setErr(x.message); }
  };
  return (
    <form className="login" onSubmit={submit}>
      <b>IPO Copilot — sign in</b>
      {!configured && <div className="msg err" role="alert">No users are configured on the server, so sign-in is unavailable. See the README (Authentication).</div>}
      <input value={u} onChange={(e) => setU(e.target.value)} aria-label="username" placeholder="username" autoComplete="username" />
      <input type="password" value={p} onChange={(e) => setP(e.target.value)} aria-label="password" placeholder="password" autoComplete="current-password" />
      <button type="submit">Sign in</button>
      {err && <div className="msg err" role="alert">{err}</div>}
    </form>
  );
}

function Workspace({ session, onLogout, insecure }) {
  const [devUser, setUser] = useState("analyst1");
  const [devRole, setRole] = useState("reviewer");
  const user = session ? session.user : devUser;
  const role = session ? session.role : devRole;
  const api = useMemo(() => makeApi(user, role, session && session.token), [user, role, session]);
  const [cases, setCases] = useState([]);
  const [caseId, setCaseId] = useState("");
  const [fields, setFields] = useState([]);
  const [exceptions, setExceptions] = useState([]);
  const [versions, setVersions] = useState(null);
  const [audit, setAudit] = useState([]);
  const [sel, setSel] = useState(null);
  const [img, setImg] = useState(null);
  const [reason, setReason] = useState("");
  const [newValue, setNewValue] = useState("");
  const [docs, setDocs] = useState([]);
  const [citeDoc, setCiteDoc] = useState("");
  const [citePage, setCitePage] = useState("");
  const [scen, setScen] = useState([{ name: "A", amount: "" }]);
  const [policy, setPolicy] = useState(null);
  const [msg, setMsg] = useState(null);
  const [tick, setTick] = useState(0);   // bumps to refresh child panels

  // quiet: background refreshes must not erase a message from the user's last action
  const guard = useCallback(async (fn, ok, quiet = false) => {
    try { if (!quiet) setMsg(null); const r = await fn(); if (ok) setMsg({ ok: true, text: ok }); return r; }
    catch (e) { setMsg({ ok: false, text: e.message }); }
  }, []);

  const refresh = useCallback(async () => {
    if (!caseId) return;
    const [f, e, v, a] = await Promise.all([api.fields(caseId), api.exceptions(caseId), api.versions(caseId), api.audit(caseId).catch(() => [])]);
    api.documents(caseId).then(setDocs).catch(() => setDocs([])); setFields(f); setExceptions(e); setVersions(v); setAudit(a); setTick((t) => t + 1);
  }, [api, caseId]);

  useEffect(() => { guard(async () => setCases(await api.cases()), null, true); }, [api, guard, caseId]);
  useEffect(() => { guard(refresh, null, true); }, [refresh, guard]);
  useEffect(() => {
    setImg(null);
    if (caseId && sel?.page) api.image(caseId, sel.name).then(setImg).catch(() => setImg(null));
  }, [sel?.name, sel?.page, caseId, api]);

  const act = (fn, ok) => guard(async () => { await fn(); await refresh(); }, ok);
  const counts = exceptions.reduce((m, r) => ((m[r.category] = (m[r.category] || 0) + 1), m), {});
  const queue = [
    counts.conflicting_value || counts.extraction_mismatch ? `${(counts.conflicting_value || 0) + (counts.extraction_mismatch || 0)} conflict` : null,
    counts.low_confidence ? `${counts.low_confidence} low confidence` : null,
    exceptions.filter((r) => r.category === "missing_field" && r.severity === "critical").length
      ? `${exceptions.filter((r) => r.category === "missing_field" && r.severity === "critical").length} missing (critical)` : null,
    exceptions.filter((r) => r.category === "unverified_citation" && r.status === "open").length
      ? `${exceptions.filter((r) => r.category === "unverified_citation" && r.status === "open").length} unverified citation (blocks approval)` : null,
    counts.stale_market_data ? `${counts.stale_market_data} stale` : null,
    counts.policy_breach ? `${counts.policy_breach} policy breach` : null,
  ].filter(Boolean);

  const needsCite = !!sel?.needs_citation;   // decided by the backend: original value had no source
  const unverified = !!sel && sel.status === "corrected" && sel.confidence < 0.5 && !sel.citation_ack;
  const val = (f) => (f.value === null || f.value === undefined ? "—" : String(f.value));

  return (
    <div className="app">
      <header>
        <b>IPO Copilot</b>
        <select value={caseId} onChange={(e) => { setCaseId(e.target.value); setSel(null); }}>
          <option value="">select case…</option>
          {cases.map((c) => <option key={c.case_id}>{c.case_id}</option>)}
        </select>
        {versions && <span className="pill">v{versions.current} · {versions.status}</span>}
        <span className="spacer" />
        {session ? (
          <>
            <span className="pill" aria-label="signed-in">{user} · {role}</span>
            <button onClick={onLogout}>Sign out</button>
          </>
        ) : (
          <>
            <span className="pill err" title="Server runs with IPO_AUTH_MODE=dev-insecure: roles are self-asserted">DEV-INSECURE</span>
            <input value={user} onChange={(e) => setUser(e.target.value)} aria-label="user" size={10} />
            <select value={role} onChange={(e) => setRole(e.target.value)} aria-label="role">
              <option>analyst</option><option>reviewer</option><option>approver</option>
            </select>
          </>
        )}
      </header>

      {msg && <div className={"msg " + (msg.ok ? "ok" : "err")} role="alert">{msg.text}</div>}
      <div className="queue">Exceptions queue: {queue.length ? queue.join(" · ") : "none"}</div>

      <div className="grid">
        <Setup api={api} caseId={caseId} onCase={(id) => { setCaseId(id); setSel(null); }} guard={guard} refresh={refresh} />
        <Conflicts api={api} caseId={caseId} guard={guard} refresh={refresh} tick={tick} />
      </div>

      <div className="grid">
        <section>
          <h3>Fields</h3>
          <table>
            <thead><tr><th>Field</th><th>Value</th><th>Source</th><th>Conf.</th><th>Status</th></tr></thead>
            <tbody>
              {fields.map((f) => (
                <tr key={f.name} className={(sel?.name === f.name ? "sel " : "") + f.status} onClick={() => { setSel(f); setReason(""); setNewValue(""); setCiteDoc(f.doc_id || ""); setCitePage(""); }}>
                  <td>{f.name}{f.critical && <span title="critical"> *</span>}</td>
                  <td>{val(f)}{f.unit && f.value != null ? ` ${f.unit}` : ""}</td>
                  <td>{f.doc_id ? `${f.doc_id} p${f.page ?? "?"}` : "Not found"}</td>
                  <td>{f.confidence ? f.confidence.toFixed(2) : "—"}</td>
                  <td><span className={"tag " + f.status}>{label(f.status)}</span>
                    {f.status === "corrected" && f.confidence < 0.5 && <span className={"tag " + (f.citation_ack ? "verified" : "conflict")} title={f.citation_ack || "value not found on cited page"}>{f.citation_ack ? "ack'd" : "unverified source"}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section>
          <h3>Evidence and decision</h3>
          {!sel ? <p className="muted">Select a field.</p> : (
            <>
              <p><b>{sel.name}</b> · {sel.period || "no period"} · {sel.unit || "no unit"}</p>
              {sel.candidates?.length > 0 && (
                <p className="cands">{sel.candidates.map((c) => `${c.source}: ${c.value}`).join("  ·  ")}
                  {sel.status === "conflict" && <b className="err"> — mismatch raised</b>}</p>
              )}
              {sel.excerpt && <blockquote>{sel.excerpt}</blockquote>}
              {img ? <img className="page" src={img} alt={`source page ${sel.page}`} /> : <p className="muted">No page image.</p>}
              <textarea placeholder="Reason (required for any correction)…" value={reason} onChange={(e) => setReason(e.target.value)} />
              <input placeholder="Corrected value" value={newValue} onChange={(e) => setNewValue(e.target.value)} />
              {needsCite && (
                <div className="row cite">
                  <span className="err">No source on record: cite one</span>
                  <select aria-label="cited document" value={citeDoc} onChange={(e) => setCiteDoc(e.target.value)}>
                    <option value="">document…</option>{docs.map((d) => <option key={d.doc_id} value={d.doc_id}>{d.doc_id} ({d.file_name})</option>)}
                  </select>
                  <input aria-label="cited page" placeholder="page" size={5} value={citePage} onChange={(e) => setCitePage(e.target.value.replace(/\D/g, ""))} />
                </div>
              )}
              {unverified && (
                <p className="err">The cited page does not contain this value. Approval is blocked until the citation is fixed
                  (correct again with the right page) or someone other than the corrector acknowledges it with a rationale in the box above.
                  <button onClick={() => act(() => api.acknowledge(caseId, sel.name, reason), "Citation acknowledged")} disabled={!reason.trim()}>Acknowledge unverified citation</button></p>
              )}
              <div className="btns">
                <button onClick={() => act(() => api.accept(caseId, sel.name), "Accepted")}>Accept</button>
                <button disabled={!reason.trim() || !newValue.trim() || (needsCite && !(citeDoc && citePage))}
                  onClick={() => act(() => api.correct(caseId, sel.name, newValue, reason, needsCite ? { doc_id: citeDoc, page: +citePage } : {}), "Corrected")}>Correct</button>
                <button disabled={!reason.trim()} onClick={() => act(() => api.comment(caseId, sel.name, reason), "Comment saved")}>Comment</button>
              </div>
            </>
          )}
        </section>
      </div>

      <div className="grid">
        <section>
          <h3>Bid scenarios</h3>
          {scen.map((s, i) => (
            <div key={i} className="row">
              <input value={s.name} size={4} onChange={(e) => setScen(scen.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} />
              <input placeholder="amount (INR)" value={s.amount} onChange={(e) => setScen(scen.map((x, j) => j === i ? { ...x, amount: e.target.value } : x))} />
            </div>
          ))}
          <div className="btns">
            <button onClick={() => setScen([...scen, { name: String.fromCharCode(65 + scen.length), amount: "" }])}>Add</button>
            <button disabled={!caseId} onClick={() => guard(async () => {
              await api.setScenarios(caseId, scen.map((s) => ({ name: s.name, amount: s.amount === "" ? null : s.amount })));
              setPolicy(await api.runPolicy(caseId)); await refresh();
            }, "Policy run")}>Run checks</button>
          </div>
          {policy?.blocked && <p className="err">Automated conclusion blocked: {policy.blocked}</p>}
          {policy && (
            <table><tbody>
              {policy.tests.map((t, i) => (
                <tr key={i}><td>{t.rule_id}{t.scenario ? ` [${t.scenario}]` : ""}</td><td>{t.actual ?? "—"}</td><td><span className={"tag " + t.status}>{t.status}</span></td></tr>
              ))}
            </tbody></table>
          )}
        </section>

        <section>
          <h3>Versions and audit</h3>
          <div className="btns">
            <button disabled={!caseId} onClick={() => guard(async () => {
              const r = await api.generate(caseId);
              setMsg({ ok: true, text: `Generated v${r.version}: ${r.files.join(", ")}${r.ai_narrative ? "" : " (AI narrative is off: narrative sections left for the reviewer)"}` }); await refresh();
            })}>Regenerate outputs</button>
            <button disabled={!caseId || role !== "approver"} title={role !== "approver" ? "approver role required" : ""}
              onClick={() => act(() => api.approve(caseId), "Approved")}>Approve</button>
          </div>
          <table>
            <thead><tr><th>v</th><th>Action</th><th>Field</th><th>Before → After</th><th>By</th><th>Reason</th></tr></thead>
            <tbody>
              {audit.slice().reverse().slice(0, 15).map((a, i) => (
                <tr key={i}><td>{a.version}</td><td>{a.action}</td><td>{a.field}</td><td>{a.before} → {a.after}</td><td>{a.reviewer}</td><td>{a.rationale}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
      <div className="grid"><Versions api={api} caseId={caseId} versions={versions} guard={guard} tick={tick} /><span /></div>
    </div>
  );
}