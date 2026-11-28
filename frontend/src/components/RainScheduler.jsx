import React, { useState } from 'react'
import { api, fmt } from '../api.js'

/** Feature 3 (part 1): rain-aware scheduler - 72 h outlook, delay banner, 14-day rain strip. */
export default function RainScheduler({ rec: liveRec, panelId, horizon = 7 }) {
  const [sim, setSim] = useState(null)        // simulated what-if recommendation
  const [mm, setMm] = useState(20)
  const [day, setDay] = useState(2)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  async function simulate(rain) {
    setBusy(true); setErr('')
    try { setSim(await api('/recommend', { method: 'POST', body: { panel_id: panelId, horizon_days: horizon, rain_override: rain } })) }
    catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  const rec = sim || liveRec
  const ro = rec?.rain_outlook
  if (!ro) return <p className="muted">Rain outlook needs a valid recommendation (check data quality).</p>
  const w = ro.window_days
  const maxMm = Math.max(10, ...ro.days.map(d => d.rain_mm))
  const win = rec.window_start ? [rec.window_start, rec.window_end] : null
  const state = ro.delayed_by_rain ? 'delay' : ro.rain_within_window ? 'rain' : 'clear'
  const msg = {
    delay: ['🌧', `Cleaning delayed - rain forecast within ${w * 24} hours`, `A wash now would be wasted. Next safe wash date: ${ro.resume_date ? fmt.date(ro.resume_date) : 'after the rain'}.`],
    rain: ['🌦', `Rain forecast within ${w * 24} hours`, 'A cleaning was not due anyway, so nothing to delay. The rain may wash some dust off naturally.'],
    clear: ['☀', `No heavy rain in the next ${w * 24} hours`, 'Rain is not blocking a wash. The decision depends only on cost vs recovered energy.'],
  }[state]
  return (
    <>
      <section className="card sim">
        <div className="row between wrap center"><h3 className="sec">🧪 Try a forecast</h3>{sim && <button onClick={() => setSim(null)}>Back to live forecast</button>}</div>
        <p className="muted small">See how the scheduler reacts if rain is forecast. This is a simulation - nothing is saved and no alert is raised.</p>
        <div className="row gap wrap center">
          <label className="inline">Rain in <select value={day} onChange={e => setDay(+e.target.value)}>{[1, 2, 3, 5, 7].map(d => <option key={d} value={d}>{d * 24} h</option>)}</select></label>
          <label className="inline">Amount <input type="range" min="1" max="60" value={mm} onChange={e => setMm(+e.target.value)} /> <b>{mm} mm</b></label>
          <button className="primary" disabled={busy} onClick={() => simulate(Array.from({ length: 14 }, (_, i) => (i === day - 1 ? mm : 0)))}>{busy ? 'Simulating…' : '☔ Simulate'}</button>
          <button disabled={busy} onClick={() => simulate(new Array(14).fill(0))}>☀ Dry spell</button>
        </div>
        {err && <p className="error" role="alert">{err}</p>}
        {sim && <p className="okline">Showing a simulated forecast. Decision: <b>{sim.decision === 'clean' ? 'Clean' : sim.decision === 'wait' ? 'Wait' : 'Insufficient data'}</b> - {sim.reason}</p>}
      </section>
      <div className={`banner rain-${state}`}><span className="bicon" aria-hidden>{msg[0]}</span>
        <div><b>{msg[1]}</b><div className="small">{msg[2]}</div></div>
        {ro.delayed_by_rain && <div className="saved"><span>💧 ~{ro.water_saved_l.toLocaleString('en-IN')} L water</span><span>₹ {ro.cost_saved_rs.toLocaleString('en-IN')} not wasted</span></div>}
      </div>
      <section className="card"><h3 className="sec">Next {w * 24} hours</h3>
        <div className="hours">{ro.days.slice(0, w).map((d, i) => (
          <div key={d.date} className={`hr ${d.heavy ? 'heavy' : d.rain_mm > 0 ? 'light' : ''}`}>
            <small>{i === 0 ? 'Tomorrow' : `+${(i + 1) * 24} h`}</small><b>{fmt.date(d.date).slice(0, 6)}</b>
            <div className="drop-bar" aria-hidden><i style={{ height: Math.max(4, d.rain_mm / maxMm * 100) + '%' }} /></div>
            <span>{d.rain_mm} mm</span><em>{d.heavy ? 'Heavy - blocks wash' : d.rain_mm > 0 ? 'Light' : 'Dry'}</em>
          </div>))}</div>
      </section>
      <section className="card"><h3 className="sec">14-day rain forecast</h3>
        <div className="strip">{ro.days.map((d, i) => {
          const inWin = win && d.date >= win[0] && d.date <= win[1]
          return (
            <div key={d.date} className={`cell ${d.heavy ? 'heavy' : ''} ${inWin ? 'win' : ''} ${i < w ? 'next' : ''}`} title={`${d.date}: ${d.rain_mm} mm`}>
              <div className="bar"><i style={{ height: Math.max(3, d.rain_mm / maxMm * 100) + '%' }} /></div><small>{d.date.slice(8)}</small></div>)
        })}</div>
        <div className="legend"><span><i style={{ background: 'var(--c-rain)' }} />rain (mm)</span><span><i style={{ background: 'var(--c-rain-hi)' }} />heavy ≥ {ro.threshold_mm} mm</span>{win && <span><i className="mk" />recommended cleaning window</span>}</div>
        <p className="muted small">Rule: no wash if rain ≥ {ro.threshold_mm} mm is forecast within {w * 24} h after it. Source: {ro.source}.</p>
      </section>
    </>
  )
}
