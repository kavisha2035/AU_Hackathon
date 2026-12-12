// Thin API client. Auth is a header stub (X-User / X-Role) matching the backend.
export function makeApi(user, role) {
  const h = { "X-User": user, "X-Role": role };
  const call = async (path, opts = {}) => {
    const r = await fetch("/api" + path, { ...opts, headers: { ...h, ...(opts.headers || {}) } });
    if (!r.ok) {
      const body = await r.json().catch(() => ({}));
      throw new Error(body.detail || `${r.status} ${r.statusText}`);
    }
    return r.headers.get("content-type")?.includes("json") ? r.json() : r;
  };
  const post = (p, body) =>
    call(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  return {
    cases: () => call("/cases"),
    createCase: (id, type) => post(`/cases?case_id=${encodeURIComponent(id)}&ipo_type=${type}`),
    upload: (c, form) => call(`/cases/${c}/documents`, { method: "POST", body: form }),
    extract: (c) => post(`/cases/${c}/extract`),
    conflicts: (c) => call(`/cases/${c}/conflicts`),
    resolve: (c, field, chosen_index, rationale) => post(`/cases/${c}/conflicts/${field}/resolve`, { chosen_index, rationale }),
    outputs: (c) => call(`/cases/${c}/outputs`),
    diff: (c, a, b) => call(`/cases/${c}/diff?a=${a}&b=${b}`),
    downloadFile: async (c, name) => {
      const url = URL.createObjectURL(await (await call(`/cases/${c}/outputs/${name}`)).blob());
      const a = document.createElement("a"); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url);
    },
    fields: (c) => call(`/cases/${c}/fields`),
    exceptions: (c) => call(`/cases/${c}/exceptions`),
    versions: (c) => call(`/cases/${c}/versions`),
    audit: (c) => call(`/cases/${c}/audit`),
    accept: (c, f) => post(`/cases/${c}/fields/${f}/accept`),
    correct: (c, f, value, reason, cite = {}) => post(`/cases/${c}/fields/${f}/correct`, { value, reason, ...cite }),
    acknowledge: (c, f, rationale) => post(`/cases/${c}/fields/${f}/acknowledge-citation`, { rationale }),
    documents: (c) => call(`/cases/${c}/documents`),
    comment: (c, f, text) => post(`/cases/${c}/fields/${f}/comment?text=${encodeURIComponent(text)}`),
    setScenarios: (c, list) => call(`/cases/${c}/scenarios`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(list) }),
    runPolicy: (c) => post(`/cases/${c}/policy/run`),
    generate: (c) => post(`/cases/${c}/generate`),
    approve: (c) => post(`/cases/${c}/approve`),
    imageUrl: (c, f) => `/api/cases/${c}/fields/${f}/page-image`,
    // <img> cannot send headers, so fetch the image as a blob
    image: async (c, f) => URL.createObjectURL(await (await call(`/cases/${c}/fields/${f}/page-image`)).blob()),
    download: async (c, name) => URL.createObjectURL(await (await call(`/cases/${c}/outputs/${name}`)).blob()),
  };
}
