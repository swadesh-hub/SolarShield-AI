import React, { useEffect, useState } from 'react'
import { api, fmt } from '../api.js'
import { RiskBadge, Decision, Badge, Err, Loading } from './Common.jsx'
import { useToast } from './Toast.jsx'

const ALERT_LABEL = { high_risk: 'High risk', break_even: 'Break-even crossed', missing_data: 'Missing / late data', model_fallback: 'Model fallback', health_poor: 'Poor panel health' }

/* ---------------- Alerts (IF-UI-5) ---------------- */
export function Alerts() {
  const [rows, setRows] = useState(null)
  const [err, setErr] = useState('')
  const [tab, setTab] = useState('active')
  const toast = useToast()
  const load = () => api('/alerts').then(setRows).catch(e => setErr(e.message))
  useEffect(() => { load() }, [])
  const resolve = async id => { try { await api(`/alerts/${id}/resolve`, { method: 'POST' }); toast('Alert resolved'); load() } catch (e) { setErr(e.message) } }
  if (!rows) return <><Err e={err} /><Loading what="alerts" /></>
  return (
    <>
      <div className="row between wrap center"><h2 className="sr-only">Alerts</h2>
        <div className="seg" role="group" aria-label="Alert status">{['active', 'resolved', 'all'].map(t => <button key={t} className={tab === t ? 'on' : ''} onClick={() => setTab(t)}>{t[0].toUpperCase() + t.slice(1)} ({rows.filter(a => t === 'all' || a.status === t).length})</button>)}</div></div><Err e={err} />
      {!rows.filter(a => tab === 'all' || a.status === tab).length ? <p className="muted">✔ Nothing needs your attention right now. We will list any problems here, such as high dust levels, missing data or a poor health-check score.</p> : (
        <div className="table-wrap"><table>
          <thead><tr><th>Time</th><th>Panel</th><th>Type</th><th>Message</th><th>Status</th><th /></tr></thead>
          <tbody>{rows.filter(a => tab === 'all' || a.status === tab).map(a => (
            <tr key={a.id}><td>{fmt.dt(a.ts)}</td><td>{a.panel_name}</td><td><Badge tone={a.type === 'high_risk' ? 'bad' : 'warn'}>{ALERT_LABEL[a.type] || a.type}</Badge></td>
              <td>{a.message}</td><td>{a.status}</td>
              <td>{a.status === 'active' && <button onClick={() => resolve(a.id)}>Resolve</button>}</td></tr>))}</tbody>
        </table></div>)}
    </>
  )
}

/* ---------------- Maintenance history (IF-UI-6) ---------------- */
export function History({ user, panels }) {
  const [pid, setPid] = useState(panels[0]?.panel_id)
  const [h, setH] = useState(null)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const [form, setForm] = useState({ date: new Date().toISOString().slice(0, 10), type: 'manual', cost_rs: 2500 })
  const toast = useToast()
  const canLog = ['maintenance', 'manager', 'admin'].includes(user.role)
  const load = () => { if (pid) api(`/history/${pid}`).then(setH).catch(e => setErr(e.message)) }
  useEffect(() => { setH(null); load() }, [pid]) // eslint-disable-line

  async function save(e) {
    e.preventDefault(); setErr(''); setOk('')
    try {
      const r = await api('/cleaning-events', { method: 'POST', body: { panel_id: pid, date: form.date, type: form.type, cost_rs: +form.cost_rs } })
      setOk(r.message); toast('Cleaning event saved'); load()
    } catch (ex) { setErr(ex.message) }
  }
  return (
    <>
      <div className="row between wrap"><h2 className="sr-only">Maintenance history</h2>
        <select value={pid} onChange={e => setPid(+e.target.value)} aria-label="Panel">{panels.map(p => <option key={p.panel_id} value={p.panel_id}>{p.name}</option>)}</select></div>
      <Err e={err} />{ok && <p className="okline" role="status">✔ {ok}</p>}
      {canLog && (
        <form className="card form row gap wrap" onSubmit={save}>
          <strong>Record a cleaning event</strong>
          <label>Date<input type="date" value={form.date} max={new Date().toISOString().slice(0, 10)} onChange={e => setForm({ ...form, date: e.target.value })} required /></label>
          <label>Type<select value={form.type} onChange={e => setForm({ ...form, type: e.target.value })}><option value="manual">Manual</option><option value="robotic">Robotic</option><option value="water-less">Water-less</option></select></label>
          <label>Cost (Rs)<input type="number" min="0" step="1" value={form.cost_rs} onChange={e => setForm({ ...form, cost_rs: e.target.value })} required /></label>
          <button className="primary">Save</button>
        </form>)}
      {!h ? <Loading what="history" /> : (
        <>
          <h3>Cleaning events</h3>
          <div className="table-wrap"><table><thead><tr><th>Date</th><th>Type</th><th>Cost</th></tr></thead>
            <tbody>{h.cleaning_events.map(c => <tr key={c.id}><td>{fmt.date(c.date)}</td><td>{c.type}</td><td>{fmt.rs(c.cost_rs)}</td></tr>)}</tbody></table></div>
          <h3>Past predictions &amp; recommendations</h3>
          {!h.predictions.length ? <p className="muted">None yet - open the panel to create one.</p> : (
            <div className="table-wrap"><table><thead><tr><th>Generated</th><th>For</th><th>Loss (est.)</th><th>Risk</th><th>Decision</th><th>Window</th><th>Conf.</th><th>Model</th></tr></thead>
              <tbody>{h.predictions.slice(0, 40).map(p => (
                <tr key={p.id}><td>{fmt.dt(p.ts)}</td><td>{fmt.date(p.for_date)}</td><td>{fmt.pct(p.predicted_loss_pct)}</td><td><RiskBadge risk={p.risk_class} /></td>
                  <td><Decision d={p.decision} /></td><td>{p.window_start ? `${fmt.date(p.window_start)} – ${fmt.date(p.window_end)}` : '—'}</td>
                  <td>{Math.round((p.confidence || 0) * 100)}%</td><td>{p.model_version}</td></tr>))}</tbody></table></div>)}
        </>)}
    </>
  )
}

/* ---------------- Reports (IF-UI-7) ---------------- */
export function Reports({ panels }) {
  const today = new Date().toISOString().slice(0, 10)
  const [from, setFrom] = useState(new Date(Date.now() - 365 * 864e5).toISOString().slice(0, 10))
  const [to, setTo] = useState(today)
  const [site, setSite] = useState(panels[0]?.site_id)
  const [rep, setRep] = useState(null)
  const [strat, setStrat] = useState(null)
  const [err, setErr] = useState('')
  const sites = [...new Map(panels.map(p => [p.site_id, p.site_name]))]
  const load = () => api(`/reports?site_id=${site}&from=${from}&to=${to}`).then(setRep).catch(e => setErr(e.message))
  useEffect(() => { load() }, [site, from, to]) // eslint-disable-line
  useEffect(() => { api('/model/metrics').then(m => setStrat(m.strategy_comparison)).catch(() => {}) }, [])
  async function csv() {
    try {
      const res = await api(`/reports?site_id=${site}&from=${from}&to=${to}&format=csv`, { raw: true })
      const url = URL.createObjectURL(await res.blob())
      const a = Object.assign(document.createElement('a'), { href: url, download: 'solarshield_report.csv' })
      a.click(); URL.revokeObjectURL(url)
    } catch (e) { setErr(e.message) }
  }
  return (
    <>
      <h2 className="sr-only">Reports</h2><Err e={err} />
      <div className="row gap wrap center">
        <label className="inline">Site<select value={site} onChange={e => setSite(+e.target.value)}>{sites.map(([id, n]) => <option key={id} value={id}>{n}</option>)}</select></label>
        <label className="inline">From<input type="date" value={from} onChange={e => setFrom(e.target.value)} /></label>
        <label className="inline">To<input type="date" value={to} onChange={e => setTo(e.target.value)} /></label>
        <button onClick={csv}>Export CSV</button>
      </div>
      {!rep ? <Loading what="report" /> : (
        <>
          <div className="tiles card">
            <div><small>Cleanings</small><b>{rep.cleanings}</b></div>
            <div><small>Energy recovered (est.)</small><b>{fmt.kwh(rep.energy_recovered_kwh)}</b></div>
            <div><small>Total cleaning cost</small><b>{fmt.rs(rep.total_cost_rs)}</b></div>
            <div><small>Cost per kWh recovered</small><b>{rep.cost_per_kwh_recovered != null ? 'Rs ' + rep.cost_per_kwh_recovered : '—'}</b></div>
          </div>
          <p className="muted small">{rep.note}</p>
        </>)}
      {strat && (
        <section className="card"><h3>Strategy comparison - held-out test period ({strat.period_days} days)</h3>
          <div className="table-wrap"><table><thead><tr><th>Strategy</th><th>Cleanings</th><th>Cleaning cost</th><th>Lost-energy cost</th><th>Total cost</th></tr></thead>
            <tbody>{Object.entries(strat.strategies).map(([k, v]) => (
              <tr key={k} className={k === 'solarshield' ? 'hl' : ''}><td>{{ fixed_14_day: 'Fixed 14-day schedule', reactive_8pct: 'Reactive (clean at 8 % loss)', solarshield: 'SolarShield AI (cost-aware)' }[k]}</td>
                <td>{v.cleanings}</td><td>{fmt.rs(v.cleaning_cost_rs)}</td><td>{fmt.rs(v.lost_energy_rs)}</td><td><b>{fmt.rs(v.total_cost_rs)}</b></td></tr>))}</tbody></table></div>
          <p className="muted small">Simulated dataset ({strat.dataset}). Re-validate on real site data before claiming savings.</p></section>)}
    </>
  )
}
