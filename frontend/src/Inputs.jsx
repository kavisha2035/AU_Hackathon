import React, { useEffect, useState } from "react";

// Reviewer inputs that no document carries. Each form saves through an existing endpoint; nothing is assumed when left blank.
export default function Inputs({ api, caseId, guard, tick, scen, setScen }) {
  const [inp, setInp] = useState({});
  const [exp, setExp] = useState({});
  const [rate, setRate] = useState({ grade: "", outlook: "stable", entity: "issuer", agency: "" });
  const [bank, setBank] = useState({ paidup_capital_reserves_cr: "", net_worth_cr: "", capital_funds_cr: "" });
  const [rbi, setRbi] = useState({ status: "", note: "" });
  const [gmp, setGmp] = useState({ value: "", source: "", as_of: "" });
  const [days, setDays] = useState("");
  const [techLed, setTechLed] = useState(false);
  useEffect(() => {
    if (!caseId) return;
    api.inputs(caseId).then((r) => {
      const i = r.inputs || {}; setInp(i); setTechLed(!!i.tech_led); setDays(i.days_blocked ?? "");
      if (i.bank) setBank({ paidup_capital_reserves_cr: i.bank.paidup_capital_reserves_cr ?? "", net_worth_cr: i.bank.net_worth_cr ?? "", capital_funds_cr: i.bank.capital_funds_cr ?? "" });
      if (i.rbi_defaulter) setRbi(i.rbi_defaulter);
    }).catch(() => {});
  }, [caseId, tick]); // eslint-disable-line react-hooks/exhaustive-deps
  const num = (v) => (v === "" || v === undefined ? null : v);
  const save = (body, msg) => guard(async () => { await api.setInputs(caseId, body); }, msg);
  const L = (label, node) => <div className="field"><label>{label}</label>{node}</div>;
  return (
    <section>
      <h3>Reviewer inputs</h3>
      <p className="muted">Used where no document supplies the value. Blank means not entered; nothing is assumed.</p>

      <h4>Bid scenarios</h4>
      {scen.map((s, i) => (
        <div key={i} className="row">
          {L("Name", <input aria-label={`scenario ${i + 1} name`} value={s.name} onChange={(e) => setScen(scen.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} />)}
          {L("Bid amount (INR)", <input aria-label={`scenario ${i + 1} bid`} value={s.amount} onChange={(e) => setScen(scen.map((x, j) => j === i ? { ...x, amount: e.target.value } : x))} />)}
          {L("Expected subscription multiple (e.g. 25, 50)", <input aria-label={`scenario ${i + 1} multiple`} value={s.multiple ?? ""} onChange={(e) => setScen(scen.map((x, j) => j === i ? { ...x, multiple: e.target.value } : x))} />)}
        </div>
      ))}
      <div className="btns">
        <button onClick={() => setScen([...scen, { name: String.fromCharCode(65 + scen.length), amount: "", multiple: "" }])}>Add scenario</button>
        <button className="primary" disabled={!caseId} onClick={() => guard(() => api.setScenarios(caseId, scen.map((s) => ({ name: s.name.trim(), amount: num(s.amount), multiple: num(s.multiple) }))), "Scenarios saved")}>Save scenarios</button>
      </div>

      <h4>Capital-market exposure (INR; internal)</h4>
      <div className="row">
        {["issuer_existing", "annual_ipo_existing", "capmkt_existing", "industry_group_existing", "issuer_limit", "annual_ipo_limit", "capmkt_limit"].map((k) =>
          <div key={k}>{L(k.replace(/_/g, " "), <input aria-label={k} value={exp[k] ?? ""} onChange={(e) => setExp({ ...exp, [k]: e.target.value })} />)}</div>)}
      </div>
      <div className="btns"><button className="primary" disabled={!caseId} onClick={() => guard(() => api.setExposure(caseId, Object.fromEntries(Object.entries(exp).map(([k, v]) => [k, num(v)]))), "Exposure saved")}>Save exposure</button></div>

      <h4>Credit rating</h4>
      <div className="row">
        {L("Grade", <input aria-label="rating grade" placeholder="BBB+" value={rate.grade} onChange={(e) => setRate({ ...rate, grade: e.target.value })} />)}
        {L("Outlook", <input aria-label="rating outlook" value={rate.outlook} onChange={(e) => setRate({ ...rate, outlook: e.target.value })} />)}
        {L("Rated entity", <select aria-label="rating entity" value={rate.entity} onChange={(e) => setRate({ ...rate, entity: e.target.value })}><option value="issuer">issuer</option><option value="facility">bank facility</option></select>)}
        {L("Agency", <input aria-label="rating agency" value={rate.agency} onChange={(e) => setRate({ ...rate, agency: e.target.value })} />)}
      </div>
      <div className="btns"><button className="primary" disabled={!caseId || !rate.grade.trim()} onClick={() => guard(() => api.setRatings(caseId, [rate]), "Rating saved")}>Save rating</button></div>

      <h4>Bank parameters (INR crore; internal)</h4>
      <div className="row">
        {Object.keys(bank).map((k) => <div key={k}>{L(k.replace(/_/g, " "), <input aria-label={k} value={bank[k]} onChange={(e) => setBank({ ...bank, [k]: e.target.value })} />)}</div>)}
      </div>
      <div className="btns"><button className="primary" disabled={!caseId} onClick={() => save({ bank: Object.fromEntries(Object.entries(bank).map(([k, v]) => [k, num(v)])) }, "Bank parameters saved")}>Save bank parameters</button></div>

      <h4>Policy attestations</h4>
      <div className="row">
        <label><input type="checkbox" aria-label="tech led" checked={techLed} onChange={(e) => setTechLed(e.target.checked)} /> Tech-led company (profitability: 2 years instead of 3)</label>
        <button onClick={() => save({ tech_led: techLed }, "Saved")} disabled={!caseId}>Save</button>
      </div>
      <div className="row">
        {L("RBI defaulter list", <select aria-label="rbi status" value={rbi.status} onChange={(e) => setRbi({ ...rbi, status: e.target.value })}><option value="">not entered</option><option value="pass">not on the list</option><option value="fail">on the list</option></select>)}
        {L("Note", <input aria-label="rbi note" value={rbi.note || ""} onChange={(e) => setRbi({ ...rbi, note: e.target.value })} />)}
        <button className="primary" disabled={!caseId || !rbi.status} onClick={() => save({ rbi_defaulter: { status: rbi.status, note: rbi.note || "" } }, "Attestation saved")}>Save attestation</button>
      </div>

      <h4>Other</h4>
      <div className="row">
        {L("Days money is blocked", <input aria-label="days blocked" value={days} onChange={(e) => setDays(e.target.value)} />)}
        <button disabled={!caseId || days === ""} onClick={() => save({ days_blocked: parseInt(days, 10) }, "Saved")}>Save</button>
      </div>
      <div className="row">
        {L("Grey market premium (INR, unofficial)", <input aria-label="gmp value" value={gmp.value} onChange={(e) => setGmp({ ...gmp, value: e.target.value })} />)}
        {L("Source", <input aria-label="gmp source" value={gmp.source} onChange={(e) => setGmp({ ...gmp, source: e.target.value })} />)}
        {L("As of", <input type="datetime-local" aria-label="gmp as of" value={gmp.as_of} onChange={(e) => setGmp({ ...gmp, as_of: e.target.value })} />)}
        <button disabled={!caseId || !gmp.value || !gmp.source || !gmp.as_of} onClick={() => save({ grey_market_premium: { value: gmp.value, source: gmp.source, as_of: new Date(gmp.as_of).toISOString() } }, "Saved")}>Save</button>
      </div>
      <p className="muted">Grey market premium is an unofficial, volatile indicator: shown with its source and time, and not relied upon.</p>
    </section>
  );
}
