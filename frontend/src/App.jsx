import React, { useEffect, useMemo, useState, useCallback, useRef } from "react";
import { makeApi, authMode, login, logout } from "./api.js";
import Setup from "./Setup.jsx";
import Conflicts from "./Conflicts.jsx";
import Versions from "./Versions.jsx";
import Metrics from "./Metrics.jsx";
import Inputs from "./Inputs.jsx";
import {
  HomeIcon, PlusSquareIcon, FolderIcon, FileCheckIcon, ShieldCheckIcon,
  HistoryIcon, SunIcon, MoonIcon, ArrowRightIcon, ChevronsLeftIcon, ChevronsRightIcon,
  GridIcon, ListIcon,
} from "./Icons.jsx";

const STATUS = {
  verified: "Verified",
  low_confidence: "Low conf.",
  conflict: "Conflict",
  missing: "Missing",
  corrected: "Corrected",
  not_applicable: "N/A (per RHP)",
};
const CASE_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
const label = (s) => STATUS[s] || s;
// Display only: very long decimals (e.g. 0.1551774269604097770313743541) are shown to 4 places; stored values are untouched.
const shortNum = (s) => (s == null ? "—" : String(s).replace(/\d+\.\d{7,}/g, (m) => Number(m).toFixed(4)));

// Auth gate: in secure mode the user must sign in; the role is whatever the server's user record says.
export default function App() {
  const [mode, setMode] = useState(null);
  const [session, setSession] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem("ipo_session")); } catch { return null; }
  });
  useEffect(() => { authMode().then(setMode); }, []);
  const end = useCallback(() => { sessionStorage.removeItem("ipo_session"); setSession(null); }, []);
  useEffect(() => { makeApi.onUnauthorized = end; return () => { makeApi.onUnauthorized = null; }; }, [end]);

  if (!mode) return <div className="msg">Loading…</div>;
  if (mode.mode === "dev-insecure") return <Workspace insecure />;
  if (!session) return <Login configured={mode.configured} onDone={(s) => { sessionStorage.setItem("ipo_session", JSON.stringify(s)); setSession(s); }} />;
  return <Workspace session={session} onLogout={() => { logout(session.token); end(); }} />;
}

function Login({ configured, onDone }) {
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  const [fieldErrs, setFieldErrs] = useState({});
  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    const fe = {};
    if (!u.trim()) fe.u = "Username is required.";
    if (!p) fe.p = "Password is required.";
    setFieldErrs(fe);
    if (Object.keys(fe).length > 0) return;
    try {
      const r = await login(u.trim(), p);
      onDone({ token: r.token, user: r.username, role: r.role });
    } catch (x) {
      setErr(x.message);
    }
  };
  return (
    <div className="login-wrap">
      <form className="login" onSubmit={submit} noValidate>
        <div className="brand">
          <div>
            <div className="brand-title">IPO Copilot — sign in</div>
            <div className="brand-sub">AU Bank DCM · Investment Appraisal</div>
          </div>
        </div>
        {!configured && (
          <div className="msg err" role="alert">
            No users are configured on the server, so sign-in is unavailable. See the README (Authentication).
          </div>
        )}
        <div className="field">
          <label htmlFor="login-user">Username <span className="req" aria-hidden="true">*</span></label>
          <input
            id="login-user"
            className={fieldErrs.u ? "is-invalid" : ""}
            value={u}
            onChange={(e) => { setU(e.target.value); if (fieldErrs.u) setFieldErrs((x) => ({ ...x, u: undefined })); }}
            aria-label="username"
            placeholder="Username"
            autoComplete="username"
          />
          {fieldErrs.u && <span className="field-err" role="alert">{fieldErrs.u}</span>}
        </div>
        <div className="field">
          <label htmlFor="login-pass">Password <span className="req" aria-hidden="true">*</span></label>
          <input
            id="login-pass"
            type="password"
            className={fieldErrs.p ? "is-invalid" : ""}
            value={p}
            onChange={(e) => { setP(e.target.value); if (fieldErrs.p) setFieldErrs((x) => ({ ...x, p: undefined })); }}
            aria-label="password"
            placeholder="Password"
            autoComplete="current-password"
          />
          {fieldErrs.p && <span className="field-err" role="alert">{fieldErrs.p}</span>}
        </div>
        <button className="primary" type="submit">Sign in</button>
        {err && <div className="msg err" role="alert">{err}</div>}
      </form>
    </div>
  );
}

function Workspace({ session, onLogout }) {
  const [devUser, setUser] = useState("analyst1");
  const [devRole, setRole] = useState("reviewer");
  const user = session ? session.user : devUser;
  const role = session ? session.role : devRole;
  const api = useMemo(() => makeApi(user, role, session && session.token), [user, role, session]);

  const [tab, setTab] = useState("setup");
  const [page, setPage] = useState("home"); // "home" | "create" | "case"
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("ipo_sidebar_collapsed") === "1");
  const [theme, setTheme] = useState(() => localStorage.getItem("ipo_theme") || "light");
  const [cases, setCases] = useState([]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("ipo_theme", theme);
  }, [theme]);

  useEffect(() => {
    localStorage.setItem("ipo_sidebar_collapsed", collapsed ? "1" : "0");
  }, [collapsed]);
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
  const [toasts, setToasts] = useState([]);
  const toastSeq = useRef(0);
  const [tick, setTick] = useState(0);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [evErrs, setEvErrs] = useState({});
  const [scenErr, setScenErr] = useState("");

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const pushToast = useCallback((ok, text) => {
    const id = ++toastSeq.current;
    setToasts((prev) => [...prev.slice(-3), { id, ok, text }]);
    setTimeout(() => dismissToast(id), ok ? 4500 : 6500);
  }, [dismissToast]);

  const guard = useCallback(async (fn, ok, quiet = false) => {
    try {
      const r = await fn();
      if (ok && !quiet) pushToast(true, ok);
      return r;
    } catch (e) {
      pushToast(false, e.message);
    }
  }, [pushToast]);

  const refresh = useCallback(async () => {
    if (!caseId) return;
    const [f, e, v, a] = await Promise.all([
      api.fields(caseId),
      api.exceptions(caseId),
      api.versions(caseId),
      api.audit(caseId).catch(() => []),
    ]);
    api.documents(caseId).then(setDocs).catch(() => setDocs([]));
    setFields(f);
    setExceptions(e);
    setVersions(v);
    setAudit(a);
    setTick((t) => t + 1);
  }, [api, caseId]);

  const openCase = useCallback((id) => {
    setCaseId(id);
    setPage(id ? "case" : "home");
    setSel(null);
    setPolicy(null);
    setFields([]);
    setExceptions([]);
    setVersions(null);
    setAudit([]);
    setDocs([]);
    setTab("setup");
  }, []);

  useEffect(() => { guard(async () => setCases(await api.cases()), null, true); }, [api, guard, caseId]);
  useEffect(() => { guard(refresh, null, true); }, [refresh, guard]);
  useEffect(() => {
    setImg(null);
    if (caseId && sel?.page) api.image(caseId, sel.name).then(setImg).catch(() => setImg(null));
  }, [sel?.name, sel?.page, caseId, api]);

  const act = (fn, ok) => guard(async () => { await fn(); await refresh(); }, ok);

  const counts = exceptions.reduce((m, r) => ((m[r.category] = (m[r.category] || 0) + 1), m), {});
  const conflictCount = (counts.conflicting_value || 0) + (counts.extraction_mismatch || 0);
  const critMissingCount = exceptions.filter((r) => r.category === "missing_field" && r.severity === "critical").length;
  const unverifiedCiteCount = exceptions.filter((r) => r.category === "unverified_citation" && r.status === "open").length;

  const queue = [
    conflictCount ? `${conflictCount} conflict` : null,
    counts.low_confidence ? `${counts.low_confidence} low confidence` : null,
    critMissingCount ? `${critMissingCount} missing (critical)` : null,
    unverifiedCiteCount ? `${unverifiedCiteCount} unverified citation (blocks approval)` : null,
    counts.stale_market_data ? `${counts.stale_market_data} stale` : null,
    counts.policy_breach ? `${counts.policy_breach} policy breach` : null,
  ].filter(Boolean);

  const verifiedCount = fields.filter((f) => f.status === "verified" || f.status === "corrected").length;
  const filteredFields = useMemo(() => {
    const q = search.trim().toLowerCase();
    return fields.filter((f) => {
      if (statusFilter !== "all" && f.status !== statusFilter) return false;
      if (q && !f.name.toLowerCase().includes(q) && !(f.doc_id || "").toLowerCase().includes(q)) return false;
      return true;
    });
  }, [fields, search, statusFilter]);

  const needsCite = !!sel; // the API requires a cited document and page for every correction
  const unverified = !!sel && sel.status === "corrected" && sel.confidence < 0.5 && !sel.citation_ack;
  const val = (f) => (f.value === null || f.value === undefined ? "—" : String(f.value));

  const submitCorrect = () => {
    const e = {};
    if (!reason.trim()) e.reason = "Reason is required for any correction.";
    if (!newValue.trim()) e.newValue = "Corrected value is required.";
    if (needsCite) {
      if (!citeDoc) e.citeDoc = "Cited document is required.";
      if (!citePage || Number(citePage) < 1) e.citePage = "Valid page number (>= 1) is required.";
    }
    setEvErrs(e);
    if (Object.keys(e).length > 0) return;
    act(() => api.correct(caseId, sel.name, newValue.trim(), reason.trim(), needsCite ? { doc_id: citeDoc, page: +citePage } : {}), "Corrected");
  };

  const submitComment = () => {
    if (!reason.trim()) { setEvErrs({ reason: "Enter a comment or reason before saving." }); return; }
    setEvErrs({});
    act(() => api.comment(caseId, sel.name, reason.trim()), "Comment saved");
  };

  const submitAck = () => {
    if (!reason.trim()) { setEvErrs({ reason: "Rationale is required to acknowledge an unverified citation." }); return; }
    setEvErrs({});
    act(() => api.acknowledge(caseId, sel.name, reason.trim()), "Citation acknowledged");
  };

  const submitPolicy = () => {
    for (let i = 0; i < scen.length; i++) {
      const s = scen[i];
      if (!s.name.trim()) { setScenErr(`Scenario ${i + 1}: name is required.`); return; }
      if (s.amount !== "" && (!Number.isFinite(Number(s.amount)) || Number(s.amount) <= 0)) {
        setScenErr(`Scenario ${s.name}: bid amount must be a positive number.`);
        return;
      }
    }
    setScenErr("");
    guard(async () => {
      await api.setScenarios(caseId, scen.map((s) => ({ name: s.name.trim(), amount: s.amount === "" ? null : s.amount, multiple: s.multiple ? s.multiple : null })));
      setPolicy(await api.runPolicy(caseId));
      await refresh();
    }, "Policy run");
  };

  const TAB_TITLES = {
    setup: "Setup & Conflicts",
    fields: "Fields & Evidence",
    inputs: "Reviewer Inputs",
    policy: "Bid Scenarios & Policy",
    versions: "Versions, Outputs & Audit",
  };

  const pageTitle = page === "home"
    ? "Cases Dashboard"
    : page === "create"
      ? "Create New Case"
      : `${caseId} / ${TAB_TITLES[tab]}`;

  return (
    <div className="shell">
      <aside className={`sidebar ${collapsed ? "collapsed" : ""}`} aria-label="Primary navigation">
        <div className="sidebar-head">
          <div className="sidebar-brand" onClick={() => openCase("")} title="Back to Cases Dashboard">
            <div className="brand-title">IPO Copilot</div>
            <div className="brand-sub">AU Bank DCM · UC2</div>
          </div>
          <button
            type="button"
            className="collapse-btn"
            aria-label="Toggle sidebar"
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed((c) => !c)}
          >
            {collapsed ? <ChevronsRightIcon /> : <ChevronsLeftIcon />}
          </button>
        </div>

        <nav className="sidebar-nav">
          <div className="nav-group">Workspace</div>
          <button
            className={`nav-item ${page === "home" ? "active" : ""}`}
            onClick={() => openCase("")}
            title="Cases Dashboard"
          >
            <span className="nav-left"><HomeIcon /><span className="nav-label">Home</span></span>
            <span className="nav-badge">{cases.length}</span>
          </button>
          <button
            className={`nav-item ${page === "create" ? "active" : ""}`}
            onClick={() => { setCaseId(""); setPage("create"); }}
            title="Create Case"
          >
            <span className="nav-left"><PlusSquareIcon /><span className="nav-label">Create Case</span></span>
          </button>

          {caseId && (
            <>
              <div className="nav-group">Case · {caseId}</div>
              <button
                className={`nav-item ${page === "case" && tab === "setup" ? "active" : ""}`}
                onClick={() => { setPage("case"); setTab("setup"); }}
                title="Setup & Conflicts"
              >
                <span className="nav-left"><FolderIcon /><span className="nav-label">Setup &amp; Conflicts</span></span>
                {conflictCount > 0 && <span className="nav-badge">{conflictCount}</span>}
              </button>
              <button
                className={`nav-item ${page === "case" && tab === "fields" ? "active" : ""}`}
                onClick={() => { setPage("case"); setTab("fields"); }}
                title="Fields & Evidence"
              >
                <span className="nav-left"><FileCheckIcon /><span className="nav-label">Fields &amp; Evidence</span></span>
                {fields.length > 0 && <span className="nav-badge">{fields.length}</span>}
              </button>
              <button
                className={`nav-item ${page === "case" && tab === "inputs" ? "active" : ""}`}
                onClick={() => { setPage("case"); setTab("inputs"); }}
                title="Reviewer inputs"
              >
                <span className="nav-left"><ShieldCheckIcon /><span className="nav-label">Inputs</span></span>
              </button>
              <button
                className={`nav-item ${page === "case" && tab === "policy" ? "active" : ""}`}
                onClick={() => { setPage("case"); setTab("policy"); }}
                title="Bid Scenarios & Policy"
              >
                <span className="nav-left"><ShieldCheckIcon /><span className="nav-label">Bid &amp; Policy</span></span>
              </button>
              <button
                className={`nav-item ${page === "case" && tab === "versions" ? "active" : ""}`}
                onClick={() => { setPage("case"); setTab("versions"); }}
                title="Versions, Outputs & Audit"
              >
                <span className="nav-left"><HistoryIcon /><span className="nav-label">Versions &amp; Audit</span></span>
              </button>
            </>
          )}
        </nav>

        <div className="sidebar-footer">
          {caseId && versions && (
            <span className={`pill ${versions.status === "approved" ? "ok" : "primary"}`}>
              v{versions.current} · {versions.status}
            </span>
          )}
          {caseId && (
            <span
              className={`pill ${queue.length ? "warn" : "ok"}`}
              title="Open exceptions requiring review or blocking approval"
            >
              {queue.length ? `Exceptions: ${queue.join(" · ")}` : "All clear · No exceptions"}
            </span>
          )}

          {session ? (
            <div className="sidebar-user">
              <div className="user-avatar" title={`${user} (${role})`}>{user.slice(0, 1)}</div>
              <div className="user-meta" aria-label="signed-in">
                <div className="user-name">{user}</div>
                <div className="user-role">{role}</div>
              </div>
              <button onClick={onLogout} style={{ padding: "5px 9px", fontSize: 12 }}>Sign out</button>
            </div>
          ) : (
            <div className="sidebar-dev">
              <div className="sidebar-user">
                <div className="user-avatar" title={`${user} (${role}) · DEV-INSECURE`}>{user.slice(0, 1)}</div>
                <div className="user-meta">
                  <div className="user-name">{user || "user"}</div>
                  <div className="user-role">{role} · DEV-INSECURE</div>
                </div>
              </div>
              <div className="row">
                <input value={user} onChange={(e) => setUser(e.target.value)} aria-label="user" placeholder="user" />
                <select value={role} onChange={(e) => setRole(e.target.value)} aria-label="role">
                  <option>analyst</option>
                  <option>reviewer</option>
                  <option>approver</option>
                </select>
              </div>
            </div>
          )}
        </div>
      </aside>

      <div className="main-col">
        <header className="topbar">
          <div>
            <div className="crumb">{pageTitle}</div>
            <div className="crumb-sub">AI extracts, code decides, humans approve</div>
          </div>

          <span className="spacer" />

          <button
            type="button"
            className="icon-btn"
            aria-label="Toggle dark mode"
            title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
          >
            {theme === "dark" ? <SunIcon /> : <MoonIcon />}
          </button>
        </header>

        {toasts.length > 0 && (
          <div className="toast-stack" aria-live="polite">
            {toasts.map((t) => (
              <div key={t.id} className={`toast ${t.ok ? "ok" : "err"}`} role="alert">
                <span className="toast-icon" aria-hidden="true">{t.ok ? "✓" : "!"}</span>
                <span className="toast-text">{t.text}</span>
                <button type="button" className="toast-close" aria-label="Dismiss notification" onClick={() => dismissToast(t.id)}>×</button>
              </div>
            ))}
          </div>
        )}

        <main className="container">
          {page === "create" ? (
            <CreateCasePage
              api={api}
              guard={guard}
              onBack={() => openCase("")}
              onCreated={async (id) => {
                setCases(await api.cases());
                openCase(id);
              }}
            />
          ) : !caseId ? (
            <HomeDashboard
              cases={cases}
              onOpen={openCase}
              onNewCase={() => { setCaseId(""); setPage("create"); }}
            />
          ) : (
            <>
              <div className="kpis">
                <div className="kpi">
                  <div className="kpi-top">
                    <div>
                      <div className="kpi-label">Extracted Fields</div>
                      <div className="kpi-value">{fields.length}</div>
                      <div className="kpi-sub">{verifiedCount} verified / corrected</div>
                    </div>
                    <div className="kpi-icon blue"><FileCheckIcon /></div>
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-top">
                    <div>
                      <div className="kpi-label">Open Conflicts</div>
                      <div className="kpi-value">{conflictCount}</div>
                      <div className="kpi-sub">{counts.low_confidence || 0} low confidence</div>
                    </div>
                    <div className="kpi-icon amber"><FolderIcon /></div>
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-top">
                    <div>
                      <div className="kpi-label">Critical Gaps</div>
                      <div className="kpi-value">{critMissingCount + unverifiedCiteCount}</div>
                      <div className="kpi-sub">{critMissingCount} missing · {unverifiedCiteCount} unverified cite</div>
                    </div>
                    <div className="kpi-icon indigo"><ShieldCheckIcon /></div>
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-top">
                    <div>
                      <div className="kpi-label">Policy &amp; Docs</div>
                      <div className="kpi-value">{docs.length} docs</div>
                      <div className="kpi-sub">
                        {policy ? (policy.blocked ? (policy.overall === "PARTIAL" ? "Partial" : "Blocked") : `${policy.tests.length} checks run`) : "Policy not run"}
                      </div>
                    </div>
                    <div className="kpi-icon emerald"><HistoryIcon /></div>
                  </div>
                </div>
              </div>

            {tab === "setup" && (
              <div className="grid">
                <Setup api={api} caseId={caseId} guard={guard} refresh={refresh} />
                <Conflicts api={api} caseId={caseId} guard={guard} refresh={refresh} tick={tick} />
              </div>
            )}

        {tab === "fields" && (
          <>
          <div className="grid split">
            <section className="scroll-panel">
              <h3>
                <span>Fields</span>
                <span className="muted">{filteredFields.length} of {fields.length}</span>
              </h3>
              <div className="filter-bar">
                <input
                  placeholder="Search field or doc ID…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
                <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="filter status">
                  <option value="all">All statuses</option>
                  <option value="conflict">Conflict</option>
                  <option value="low_confidence">Low conf.</option>
                  <option value="missing">Missing</option>
                  <option value="verified">Verified</option>
                  <option value="corrected">Corrected</option>
                  <option value="not_applicable">N/A</option>
                </select>
              </div>
              <table>
                <thead>
                  <tr><th>Field</th><th>Value</th><th>Source</th><th>Conf.</th><th>Status</th></tr>
                </thead>
                <tbody>
                  {filteredFields.map((f) => (
                    <tr
                      key={f.name}
                      className={`clickable ${sel?.name === f.name ? "sel " : ""}${f.status}`}
                      onClick={() => { setSel(f); setReason(""); setNewValue(""); setCiteDoc(f.doc_id || ""); setCitePage(""); setEvErrs({}); }}
                    >
                      <td>{f.name}{f.critical && <span className="err" title="critical"> *</span>}</td>
                      <td>{val(f)}{f.unit && f.value != null ? ` ${f.unit}` : ""}</td>
                      <td>{f.doc_id ? `${f.doc_id} p${f.page ?? "?"}` : "Not found"}</td>
                      <td>{f.confidence ? f.confidence.toFixed(2) : "—"}</td>
                      <td>
                        <span className={"tag " + f.status}>{label(f.status)}</span>
                        {f.status === "corrected" && f.confidence < 0.5 && (
                          <span
                            className={"tag " + (f.citation_ack ? "verified" : "conflict")}
                            style={{ marginLeft: 4 }}
                            title={f.citation_ack || "value not found on cited page"}
                          >
                            {f.citation_ack ? "ack'd" : "unverified source"}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                  {filteredFields.length === 0 && (
                    <tr><td colSpan={5} className="muted">No fields match the current filter.</td></tr>
                  )}
                </tbody>
              </table>
            </section>

            <section className="scroll-panel">
              <h3>Evidence and decision</h3>
              {!sel ? (
                <p className="muted">Select a field from the table to inspect its source citation, page image, and record a decision.</p>
              ) : (
                <>
                  <div className="row">
                    <b>{sel.name}</b>
                    <span className="pill">{sel.period || "no period"}</span>
                    <span className="pill">{sel.unit || "no unit"}</span>
                  </div>
                  {(sel.period_months || sel.source_unit || sel.unit_note) && (
                    <p className="muted">
                      {sel.period_months ? `Period: ${sel.period_months} months (${sel.period_basis === "header" ? "read from the column header" : "implied by the FY label"}). ` : ""}
                      {sel.source_unit ? `Unit as printed: ${sel.source_unit}. ` : ""}
                      {sel.unit_note || ""}
                    </p>
                  )}
                  {sel.candidates?.length > 0 && (
                    <p className="cands">
                      {sel.candidates.map((c) => `${c.source}: ${c.value}`).join("  ·  ")}
                      {sel.status === "conflict" && <b className="err"> — mismatch raised</b>}
                    </p>
                  )}
                  {sel.excerpt && <blockquote>{sel.excerpt}</blockquote>}
                  {img ? <img className="page" src={img} alt={`source page ${sel.page}`} /> : <p className="muted">No page image.</p>}
                  <div className="field" style={{ marginTop: 8 }}>
                    <label htmlFor="ev-reason">Reason / Rationale <span className="req" aria-hidden="true">*</span></label>
                    <textarea
                      id="ev-reason"
                      className={evErrs.reason ? "is-invalid" : ""}
                      placeholder="Reason (required for correction, comment, or citation acknowledgement)…"
                      value={reason}
                      onChange={(e) => { setReason(e.target.value); if (evErrs.reason) setEvErrs((x) => ({ ...x, reason: undefined })); }}
                    />
                    {evErrs.reason && <span className="field-err" role="alert">{evErrs.reason}</span>}
                  </div>
                  <div className="field" style={{ marginTop: 8 }}>
                    <label htmlFor="ev-newval">Corrected Value <span className="req" aria-hidden="true">*</span></label>
                    <input
                      id="ev-newval"
                      className={`full-input ${evErrs.newValue ? "is-invalid" : ""}`}
                      placeholder="Corrected value (required when correcting)"
                      value={newValue}
                      onChange={(e) => { setNewValue(e.target.value); if (evErrs.newValue) setEvErrs((x) => ({ ...x, newValue: undefined })); }}
                    />
                    {evErrs.newValue && <span className="field-err" role="alert">{evErrs.newValue}</span>}
                  </div>
                  {needsCite && (
                    <div style={{ marginTop: 8 }}>
                      <span className="err" style={{ fontSize: 12, fontWeight: 600 }}>{sel?.needs_citation ? "No source on record — citation required" : "Cite the document and page supporting the new value"} <span className="req">*</span></span>
                      <div className="row cite" style={{ marginTop: 4 }}>
                        <select
                          aria-label="cited document"
                          className={evErrs.citeDoc ? "is-invalid" : ""}
                          value={citeDoc}
                          onChange={(e) => { setCiteDoc(e.target.value); if (evErrs.citeDoc) setEvErrs((x) => ({ ...x, citeDoc: undefined })); }}
                        >
                          <option value="">document…</option>
                          {docs.map((d) => <option key={d.doc_id} value={d.doc_id}>{d.doc_id} ({d.file_name})</option>)}
                        </select>
                        <input
                          aria-label="cited page"
                          className={evErrs.citePage ? "is-invalid" : ""}
                          placeholder="page"
                          size={5}
                          value={citePage}
                          onChange={(e) => { setCitePage(e.target.value.replace(/\D/g, "")); if (evErrs.citePage) setEvErrs((x) => ({ ...x, citePage: undefined })); }}
                        />
                      </div>
                      {(evErrs.citeDoc || evErrs.citePage) && (
                        <span className="field-err" role="alert">{evErrs.citeDoc || evErrs.citePage}</span>
                      )}
                    </div>
                  )}
                  {unverified && (
                    <div className="msg err" style={{ borderRadius: 6, margin: "8px 0" }}>
                      The cited page does not contain this value. Approval is blocked until the citation is fixed
                      (correct again with the right page) or someone other than the corrector acknowledges it with a rationale above.
                      <div className="btns">
                        <button onClick={submitAck}>
                          Acknowledge unverified citation
                        </button>
                      </div>
                    </div>
                  )}
                  <div className="btns">
                    <button className="success" onClick={() => act(() => api.accept(caseId, sel.name), "Accepted")}>Accept</button>
                    <button className="primary" onClick={submitCorrect}>Correct</button>
                    <button onClick={submitComment}>Comment</button>
                  </div>
                </>
              )}
            </section>
          </div>
          <Metrics api={api} caseId={caseId} tick={tick} />
          </>
        )}

        {tab === "inputs" && <Inputs api={api} caseId={caseId} guard={guard} tick={tick} scen={scen} setScen={setScen} />}
        {tab === "policy" && (
          <section>
            <h3>Bid scenarios &amp; Investment Policy checks</h3>
            {scen.map((s, i) => (
              <div key={i} className="row">
                <div className="field" style={{ width: 90 }}>
                  {i === 0 && <label>Name <span className="req" aria-hidden="true">*</span></label>}
                  <input
                    value={s.name}
                    aria-label={`scenario ${i + 1} name`}
                    onChange={(e) => { setScen(scen.map((x, j) => j === i ? { ...x, name: e.target.value } : x)); setScenErr(""); }}
                  />
                </div>
                <div className="field" style={{ flex: 1, maxWidth: 260 }}>
                  {i === 0 && <label>Bid Amount (INR)</label>}
                  <input
                    placeholder="e.g. 500000000"
                    value={s.amount}
                    aria-label={`scenario ${i + 1} amount`}
                    onChange={(e) => { setScen(scen.map((x, j) => j === i ? { ...x, amount: e.target.value } : x)); setScenErr(""); }}
                  />
                </div>
                <div className="field" style={{ width: 150 }}>
                  {i === 0 && <label>Subscription multiple</label>}
                  <input
                    placeholder="e.g. 25"
                    value={s.multiple ?? ""}
                    aria-label={`scenario ${i + 1} multiple`}
                    onChange={(e) => { setScen(scen.map((x, j) => j === i ? { ...x, multiple: e.target.value } : x)); setScenErr(""); }}
                  />
                </div>
              </div>
            ))}
            {scenErr && <div className="field-err" role="alert" style={{ marginBottom: 8 }}>{scenErr}</div>}
            <div className="btns">
              <button onClick={() => setScen([...scen, { name: String.fromCharCode(65 + scen.length), amount: "" }])}>Add scenario</button>
              <button className="primary" disabled={!caseId} onClick={submitPolicy}>Run checks</button>
            </div>
            {policy?.blocked && <p className="err">Overall result: {policy.overall || "BLOCKED"}. Only these are blocked: {policy.blocked}</p>}
            {policy?.policy && (
              <p className="muted">
                Policy {policy.policy.policy_version || "version not set"} · rules verified {policy.policy.rules_verified}/{policy.policy.rules_total} ·
                clauses resolved {policy.policy.clauses_resolved}/{policy.policy.rules_total}
              </p>
            )}
            {policy && (
              <table style={{ marginTop: 12 }}>
                <thead><tr><th>Rule</th><th>Clause</th><th>Threshold</th><th>Actual</th><th>Status</th><th>Note</th></tr></thead>
                <tbody>
                  {policy.tests.map((t, i) => (
                    <tr key={i}>
                      <td>{t.rule_id}{t.scenario ? ` [${t.scenario}]` : ""}</td>
                      <td>{t.clause || "—"}</td>
                      <td>{t.threshold || "—"}</td>
                      <td title={t.actual ?? ""}>{shortNum(t.actual)}</td>
                      <td><span className={"tag " + t.status}>{t.status}</span></td>
                      <td className="muted">{t.note || ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        )}

        {tab === "versions" && (
          <div className="grid">
            <Versions api={api} caseId={caseId} versions={versions} guard={guard} tick={tick} />
            <section className="scroll-panel">
              <h3>Approval &amp; Audit trail</h3>
              <div className="btns" style={{ marginBottom: 12 }}>
                <button
                  className="primary"
                  disabled={!caseId}
                  onClick={() => guard(async () => {
                    const r = await api.generate(caseId);
                    pushToast(
                      true,
                      `Generated v${r.version}: ${r.files.join(", ")}${r.ai_narrative ? "" : " (AI narrative is off: narrative sections left for the reviewer)"}`,
                    );
                    await refresh();
                  })}
                >
                  Regenerate outputs
                </button>
                <button
                  className="success"
                  disabled={!caseId || role !== "approver"}
                  title={role !== "approver" ? "approver role required" : ""}
                  onClick={() => act(() => api.approve(caseId), "Approved")}
                >
                  Approve
                </button>
              </div>
              <table>
                <thead><tr><th>v</th><th>Action</th><th>Field</th><th>Source</th><th>Before → After</th><th>By</th><th>Reason</th></tr></thead>
                <tbody>
                  {audit.slice().reverse().slice(0, 50).map((a, i) => (
                    <tr key={i}>
                      <td>{a.version}</td>
                      <td>{a.action}</td>
                      <td>{a.field}</td>
                      <td>{a.source_file ? `${a.source_file}${a.page_section ? ` p${a.page_section}` : ""}` : "—"}</td>
                      <td>{a.before} → {a.after}</td>
                      <td>{a.reviewer}</td>
                      <td>{a.rationale}</td>
                    </tr>
                  ))}
                  {audit.length === 0 && (
                    <tr><td colSpan={7} className="muted">No audit events recorded yet.</td></tr>
                  )}
                </tbody>
              </table>
            </section>
          </div>
        )}
          </>
        )}
      </main>
      </div>
    </div>
  );
}

function HomeDashboard({ cases, onOpen, onNewCase }) {
  const [q, setQ] = useState("");
  const [viewMode, setViewMode] = useState(() => localStorage.getItem("ipo_cases_view") || "cards");
  useEffect(() => { localStorage.setItem("ipo_cases_view", viewMode); }, [viewMode]);

  const mainboardCount = cases.filter((c) => c.ipo_type === "mainboard").length;
  const smeCount = cases.filter((c) => c.ipo_type === "sme").length;
  const extractedCount = cases.filter((c) => (c.fields || 0) > 0).length;
  const approvedCount = cases.filter((c) => c.status === "approved").length;

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    return s ? cases.filter((c) => c.case_id.toLowerCase().includes(s) || c.ipo_type.toLowerCase().includes(s)) : cases;
  }, [cases, q]);

  return (
    <>
      <div className="kpis">
        <div className="kpi">
          <div className="kpi-top">
            <div>
              <div className="kpi-label">Total IPO Cases</div>
              <div className="kpi-value">{cases.length}</div>
              <div className="kpi-sub">Active appraisal workspaces</div>
            </div>
            <div className="kpi-icon blue"><HomeIcon /></div>
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-top">
            <div>
              <div className="kpi-label">Mainboard / SME</div>
              <div className="kpi-value">{mainboardCount} / {smeCount}</div>
              <div className="kpi-sub">By listing segment</div>
            </div>
            <div className="kpi-icon indigo"><FolderIcon /></div>
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-top">
            <div>
              <div className="kpi-label">Extracted</div>
              <div className="kpi-value">{extractedCount}</div>
              <div className="kpi-sub">Cases with extracted fields</div>
            </div>
            <div className="kpi-icon amber"><FileCheckIcon /></div>
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-top">
            <div>
              <div className="kpi-label">Approved</div>
              <div className="kpi-value">{approvedCount}</div>
              <div className="kpi-sub">Signed off by approver</div>
            </div>
            <div className="kpi-icon emerald"><ShieldCheckIcon /></div>
          </div>
        </div>
      </div>

      <section>
        <div className="card-head" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <div>
            <h3>All IPO Cases</h3>
            <p className="card-sub">Select any case card to open its document ingestion, evidence review, and policy checks.</p>
          </div>
          <button className="primary btn-icon" onClick={onNewCase}>
            <PlusSquareIcon />
            <span>Create Case</span>
          </button>
        </div>

        <div className="filter-bar">
          <input placeholder="Search cases by ID or IPO type…" value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="view-toggle" role="group" aria-label="Cases view mode">
            <button type="button" className={viewMode === "cards" ? "active" : ""} onClick={() => setViewMode("cards")}>
              <GridIcon /><span>Cards</span>
            </button>
            <button type="button" className={viewMode === "table" ? "active" : ""} onClick={() => setViewMode("table")}>
              <ListIcon /><span>Table</span>
            </button>
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="muted" style={{ padding: "24px 0" }}>
            {cases.length === 0
              ? "No cases yet. Click Create Case above or in the sidebar to start your first IPO appraisal."
              : "No cases match your search."}
          </div>
        ) : viewMode === "table" ? (
          <table>
            <thead>
              <tr><th>Case ID</th><th>IPO Type</th><th>Fields</th><th>Version</th><th>Status</th><th></th></tr>
            </thead>
            <tbody>
              {filtered.map((c) => (
                <tr key={c.case_id} className="clickable" onClick={() => onOpen(c.case_id)}>
                  <td><b>{c.case_id}</b></td>
                  <td><span className="pill">{c.ipo_type}</span></td>
                  <td>{c.fields ?? 0}</td>
                  <td>{c.version ? `v${c.version}` : "—"}</td>
                  <td>
                    <span className={`tag ${c.status === "approved" ? "verified" : "low_confidence"}`}>
                      {c.status || "new"}
                    </span>
                  </td>
                  <td style={{ textAlign: "right" }}>
                    <button
                      className="primary btn-icon"
                      onClick={(e) => { e.stopPropagation(); onOpen(c.case_id); }}
                    >
                      <span>Open Case</span>
                      <ArrowRightIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div className="case-cards">
            {filtered.map((c) => (
              <div key={c.case_id} className="case-card" onClick={() => onOpen(c.case_id)}>
                <div className="case-card-top">
                  <div className="case-card-title">{c.case_id}</div>
                  <span className={`tag ${c.status === "approved" ? "verified" : "low_confidence"}`}>
                    {c.status || "new"}
                  </span>
                </div>
                <div className="case-card-stats">
                  <div>
                    <div className="case-stat-label">IPO Type</div>
                    <div className="case-stat-val">{c.ipo_type}</div>
                  </div>
                  <div>
                    <div className="case-stat-label">Fields</div>
                    <div className="case-stat-val">{c.fields ?? 0}</div>
                  </div>
                  <div>
                    <div className="case-stat-label">Version</div>
                    <div className="case-stat-val">{c.version ? `v${c.version}` : "—"}</div>
                  </div>
                </div>
                <div className="case-card-foot">
                  <button
                    className="primary btn-icon"
                    onClick={(e) => { e.stopPropagation(); onOpen(c.case_id); }}
                  >
                    <span>Open Case</span>
                    <ArrowRightIcon />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  );
}

function CreateCasePage({ api, guard, onBack, onCreated }) {
  const [newId, setNewId] = useState("");
  const [ipoType, setIpoType] = useState("");
  const [errs, setErrs] = useState({});

  const handleCreate = (e) => {
    e.preventDefault();
    const id = newId.trim();
    const fe = {};
    if (!id) fe.id = "Case ID is required.";
    else if (!CASE_ID_RE.test(id)) fe.id = "Use 1–64 chars: start with letter/digit, then letters, digits, _ or -.";
    if (!ipoType) fe.type = "Please select an IPO type.";
    setErrs(fe);
    if (Object.keys(fe).length > 0) return;

    guard(async () => {
      await api.createCase(id, ipoType);
      setNewId("");
      setIpoType("");
      await onCreated(id);
    }, `Case ${id} created`);
  };

  return (
    <section style={{ maxWidth: 640 }}>
      <div className="card-head">
        <h3>Create New IPO Case</h3>
        <p className="card-sub">Create a new appraisal workspace and redirect directly to document setup.</p>
      </div>
      <form onSubmit={handleCreate} noValidate>
        <div className="form-grid">
          <div className="field span-2">
            <label htmlFor="home-case-id">Case ID <span className="req" aria-hidden="true">*</span></label>
            <input
              id="home-case-id"
              className={errs.id ? "is-invalid" : ""}
              placeholder="e.g. tonbo_ipo_2026"
              value={newId}
              onChange={(e) => { setNewId(e.target.value); if (errs.id) setErrs((x) => ({ ...x, id: undefined })); }}
            />
            {errs.id && <span className="field-err" role="alert">{errs.id}</span>}
          </div>
          <div className="field span-2">
            <label htmlFor="home-ipo-type">IPO Type <span className="req" aria-hidden="true">*</span></label>
            <select
              id="home-ipo-type"
              className={errs.type ? "is-invalid" : ""}
              value={ipoType}
              onChange={(e) => { setIpoType(e.target.value); if (errs.type) setErrs((x) => ({ ...x, type: undefined })); }}
            >
              <option value="">Select IPO type…</option>
              <option value="mainboard">mainboard</option>
              <option value="sme">sme</option>
            </select>
            {errs.type && <span className="field-err" role="alert">{errs.type}</span>}
          </div>
        </div>
        <div className="btns">
          <button type="button" onClick={onBack}>Cancel</button>
          <button type="submit" className="primary btn-icon">
            <PlusSquareIcon />
            <span>Create &amp; Open Case</span>
            <ArrowRightIcon />
          </button>
        </div>
      </form>
    </section>
  );
}
