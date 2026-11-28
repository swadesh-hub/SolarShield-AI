import React, { useEffect, useState } from 'react'
import { api, fmt } from '../api.js'
import { Err, Loading, Badge } from './Common.jsx'
import { useToast } from './Toast.jsx'

const FIELDS = [
  ['tariff_rs_kwh', 'Tariff (Rs/kWh)'], ['labour_rs', 'Labour (Rs)'], ['water_rs', 'Water (Rs)'], ['equipment_rs', 'Equipment (Rs)'],
  ['mobilization_rs', 'Mobilization (Rs)'], ['risk_low_pct', 'Low/Medium threshold (%)'], ['risk_high_pct', 'Medium/High threshold (%)'],
  ['rain_threshold_mm', 'Rain threshold (mm)'], ['min_quality', 'Minimum data quality (0-1)'], ['low_irradiance_wm2', 'Low-irradiance cut-off (W/m²)'],
]

export default function Settings({ user, panels }) {
  const canEdit = ['manager', 'admin'].includes(user.role)
  const isAdmin = user.role === 'admin'
  const [site, setSite] = useState(panels[0]?.site_id)
  const [cfg, setCfg] = useState(null)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const toast = useToast()
  const sites = [...new Map(panels.map(p => [p.site_id, p.site_name]))]
  useEffect(() => { setCfg(null); api(`/config/costs?site_id=${site}`).then(setCfg).catch(e => setErr(e.message)) }, [site])

  async function save(e) {
    e.preventDefault(); setErr(''); setOk('')
    const body = { site_id: site }
    FIELDS.forEach(([k]) => { body[k] = +cfg[k] })
    try { setCfg(await api('/config/costs', { method: 'PUT', body })); setOk('Saved. New recommendations will use these values.'); toast('Settings saved') } catch (ex) { setErr(ex.message) }
  }
  return (
    <>
      <h2 className="sr-only">Settings</h2>
      <section className="card">
        <div className="row between wrap"><h3>Costs &amp; thresholds</h3>
          <select value={site} onChange={e => setSite(+e.target.value)} aria-label="Site">{sites.map(([id, n]) => <option key={id} value={id}>{n}</option>)}</select></div>
        <Err e={err} />{ok && <p className="okline" role="status">✔ {ok}</p>}
        {!cfg ? <Loading what="configuration" /> : (
          <form onSubmit={save}>
            <div className="grid fields">{FIELDS.map(([k, l]) => (
              <label key={k}>{l}<input type="number" step="any" min="0" value={cfg[k]} disabled={!canEdit} onChange={e => setCfg({ ...cfg, [k]: e.target.value })} required /></label>))}</div>
            <p className="muted">Cleaning cost = {fmt.rs(+cfg.labour_rs + +cfg.water_rs + +cfg.equipment_rs + +cfg.mobilization_rs)} · break-even ≈ {Math.round((+cfg.labour_rs + +cfg.water_rs + +cfg.equipment_rs + +cfg.mobilization_rs) / (+cfg.tariff_rs_kwh || 1))} kWh</p>
            {canEdit ? <button className="primary">Save changes</button> : <p className="muted">Only the O&amp;M Manager or an Administrator can change these values.</p>}
          </form>)}
      </section>
      {isAdmin && <Upload sites={sites} />}
      <Models isAdmin={isAdmin} />
    </>
  )
}

function Upload({ sites }) {
  const [type, setType] = useState('output')
  const [file, setFile] = useState(null)
  const [res, setRes] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  async function go(e) {
    e.preventDefault(); setErr(''); setRes(null); setBusy(true)
    const f = new FormData(); f.append('file', file); f.append('type', type); f.append('site_id', sites[0][0])
    try { setRes(await api('/data/upload', { method: 'POST', form: f })) } catch (ex) { setErr(ex.message) } finally { setBusy(false) }
  }
  const hints = {
    output: 'timestamp, panel_id, energy_kwh (or power_kw), irradiance_wm2, optional pm10',
    weather: 'timestamp, site_id, rainfall_mm, humidity_pct, wind_ms, temperature_c, irradiance_wm2',
    cleaning: 'date, panel_id, type (manual/robotic/water-less), cost_rs',
  }
  return (
    <section className="card"><h3>Data upload (CSV)</h3>
      <form className="row gap wrap center" onSubmit={go}>
        <select value={type} onChange={e => setType(e.target.value)} aria-label="File type"><option value="output">PV output</option><option value="weather">Weather</option><option value="cleaning">Cleaning log</option></select>
        <input type="file" accept=".csv,text/csv" onChange={e => setFile(e.target.files[0])} required />
        <button className="primary" disabled={busy || !file}>{busy ? 'Importing…' : 'Import'}</button>
      </form>
      <p className="muted small">Columns: {hints[type]}</p>
      <Err e={err} />
      {res && (<><div className="row gap"><Badge>Read {res.rows_read}</Badge><Badge tone="ok">Accepted {res.accepted}</Badge><Badge tone="warn">Flagged {res.flagged}</Badge><Badge tone="bad">Rejected {res.rejected}</Badge></div>
        {res.issues.length > 0 && <ul className="assump">{res.issues.map((i, k) => <li key={k}>{i.row > 0 ? `Row ${i.row}: ` : ''}{i.message} ({i.status})</li>)}</ul>}</>)}
    </section>
  )
}

function Models({ isAdmin }) {
  const [m, setM] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const load = () => api('/model/metrics').then(setM).catch(e => setErr(e.message))
  useEffect(() => { load() }, [])
  async function train() { setBusy(true); setErr(''); try { await api('/model/train', { method: 'POST' }); await load() } catch (e) { setErr(e.message) } finally { setBusy(false) } }
  async function activate(v) { try { await api('/model/active', { method: 'PUT', body: { version: v } }); await load() } catch (e) { setErr(e.message) } }
  if (!m) return <Loading what="models" />
  const x = m.metrics
  return (
    <section className="card"><h3>Model version &amp; accuracy</h3><Err e={err} />
      {x ? (
        <div className="table-wrap"><table><thead><tr><th>Model (test period {x.test_start} → {x.test_end}, n={x.n_test})</th><th>MAE (pp)</th><th>RMSE (pp)</th></tr></thead><tbody>
          <tr className="hl"><td>Gradient Boosting (used)</td><td>{x.gradient_boosting.mae.toFixed(2)}</td><td>{x.gradient_boosting.rmse.toFixed(2)}</td></tr>
          <tr><td>Random Forest</td><td>{x.random_forest.mae.toFixed(2)}</td><td>{x.random_forest.rmse.toFixed(2)}</td></tr>
          <tr><td>Persistence baseline</td><td>{x.persistence.mae.toFixed(2)}</td><td>{x.persistence.rmse.toFixed(2)}</td></tr></tbody></table></div>) : <p className="muted">No model trained.</p>}
      {x && <p>Risk classifier: precision {x.classifier.precision.toFixed(2)}, recall {x.classifier.recall.toFixed(2)}, macro-F1 <b>{x.classifier.f1_macro.toFixed(2)}</b> (persistence F1 {x.classifier_persistence.f1_macro.toFixed(2)}).</p>}
      <p className="muted small">{m.data_note}</p>
      <p>Active version: <Badge>{m.active || 'none'}</Badge></p>
      {isAdmin && (<>
        <div className="row gap wrap">{Object.keys(m.versions).sort().reverse().map(v => <button key={v} disabled={v === m.active} onClick={() => activate(v)}>{v === m.active ? '✔ ' : 'Use '}{v}</button>)}</div>
        <button className="primary" onClick={train} disabled={busy}>{busy ? 'Training…' : 'Train new model'}</button></>)}
    </section>
  )
}
