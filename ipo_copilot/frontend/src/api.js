// Thin API client. Secure mode: Authorization bearer token (role is decided by the server).
// dev-insecure mode only (explicit server opt-in): legacy X-User / X-Role headers.
export async function authMode() {
  try { return await (await fetch("/api/auth/mode")).json(); } catch { return { mode: "secure", configured: false }; }
}
export async function login(username, password) {
  const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, password }) });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || `${r.status} ${r.statusText}`);
  return body;
}
export async function logout(token) {
  try { await fetch("/api/auth/logout", { method: "POST", headers: { Authorization: "Bearer " + token } }); } catch { /* best effort */ }
}
export function makeApi(user, role, token) {
  const h = token ? { Authorization: "Bearer " + token } : { "X-User": user, "X-Role": role };
  const call = async (path, opts = {}) => {
    const r = await fetch("/api" + path, { ...opts, headers: { ...h, ...(opts.headers || {}) } });
    if (!r.ok) {
      if (r.status === 401 && token && makeApi.onUnauthorized) makeApi.onUnauthorized();
      const body = await r.json().catch(() => ({}));
      throw new Error(body.detail || `${r.status} ${r.statusText}`);
    }
    return !opts.raw && r.headers.get("content-type")?.includes("json") ? r.json() : r;   // raw: the Response itself (files, images)
  };
  const post = (p, body) =>
    call(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  return {
    cases: () => call("/cases"),
    createCase: (id, type) => post(`/cases?case_id=${encodeURIComponent(id)}&ipo_type=${type}`),
    upload: (c, form) => call(`/cases/${c}/documents`, { method: "POST", body: form }),
    extract: (c) => post(`/cases/${c}/extract`),
    startExtract: (c) => post(`/cases/${c}/extract/start`),
    extractStatus: (c) => call(`/cases/${c}/extract/status`),
    cancelExtract: (c) => post(`/cases/${c}/extract/cancel`),
    conflicts: (c) => call(`/cases/${c}/conflicts`),
    resolve: (c, field, chosen_index, rationale) => post(`/cases/${c}/conflicts/${field}/resolve`, { chosen_index, rationale }),
    outputs: (c) => call(`/cases/${c}/outputs`),
    diff: (c, a, b) => call(`/cases/${c}/diff?a=${a}&b=${b}`),
    downloadFile: async (c, name, version) => {
      const q = version ? `?version=${version}` : "";   // any earlier version stays downloadable
      const url = URL.createObjectURL(await (await call(`/cases/${c}/outputs/${name}${q}`, { raw: true })).blob());
      const a = document.createElement("a"); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url);
    },
    fields: (c) => call(`/cases/${c}/fields`),
    exceptions: (c) => call(`/cases/${c}/exceptions`),
    versions: (c) => call(`/cases/${c}/versions`),
    audit: (c, version) => call(`/cases/${c}/audit${version ? `?version=${version}` : ""}`),
    metrics: (c) => call(`/cases/${c}/metrics`),
    accept: (c, f) => post(`/cases/${c}/fields/${f}/accept`),
    correct: (c, f, value, reason, cite = {}) => post(`/cases/${c}/fields/${f}/correct`, { value, reason, ...cite }),
    acknowledge: (c, f, rationale) => post(`/cases/${c}/fields/${f}/acknowledge-citation`, { rationale }),
    documents: (c) => call(`/cases/${c}/documents`),
    comment: (c, f, text) => post(`/cases/${c}/fields/${f}/comment`, { text }),
    setScenarios: (c, list) => call(`/cases/${c}/scenarios`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(list) }),
    inputs: (c) => call(`/cases/${c}/inputs`),
    setInputs: (c, body) => call(`/cases/${c}/inputs`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    setExposure: (c, body) => call(`/cases/${c}/exposure`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    setRatings: (c, list) => call(`/cases/${c}/ratings`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(list) }),
    runPolicy: (c) => post(`/cases/${c}/policy/run`),
    generate: (c) => post(`/cases/${c}/generate`),
    approve: (c) => post(`/cases/${c}/approve`),
    imageUrl: (c, f) => `/api/cases/${c}/fields/${f}/page-image`,
    // <img> cannot send headers, so fetch the image as a blob
    image: async (c, f) => URL.createObjectURL(await (await call(`/cases/${c}/fields/${f}/page-image`, { raw: true })).blob()),
    download: async (c, name) => URL.createObjectURL(await (await call(`/cases/${c}/outputs/${name}`, { raw: true })).blob()),
  };
}
