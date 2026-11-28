import React, { useEffect, useState } from 'react'
import { api, fmt } from '../api.js'
import LineChart from './Charts.jsx'
import WhatIf from './WhatIf.jsx'
import LossBreakdown from './LossBreakdown.jsx'
import RainScheduler from './RainScheduler.jsx'
import Gauge, { CountUp } from './Gauge.jsx'
import { useToast } from './Toast.jsx'
import { RiskBadge, Decision, Badge, Err, Loading } from './Common.jsx'

export default function PanelDetail({ panel, onBack, onAsk, initialTab }) {
  const [rec, setRec] = useState(null)
  const [series, setSeries] = useState(null)
  const [horizon, setHorizon] = useState(7)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [range, setRange] = useState(90)
  const [tab, setTab] = useState(initialTab || 'decision')
  const toast = useToast()

  async function run(h = horizon) {
    setBusy(true); setErr('')
    try { setRec(await api('/recommend', { method: 'POST', body: { panel_id: panel.panel_id, horizon_days: h } })) }
    catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  useEffect(() => { run(); api(`/panels/${panel.panel_id}/series?days=365`).then(setSeries).catch(e => setErr(e.message)) }, [panel.panel_id]) // eslint-disable-line

  if (!rec && !err) return <Loading what="recommendation" />
  const view = series ? series.slice(-range) : null
  const cleaned = view ? view.map((s, i) => (s.cleaned ? i : -1)).filter(i => i >= 0) : []
  const ratio = rec?.value_rs != null && rec?.cost_rs ? Math.min(rec.value_rs / rec.cost_rs, 2) / 2 : 0
  return (
    <>
      <div className="row between wrap"><h2 className="sr-only">{panel.name}</h2>
        <button onClick={() => onAsk(`Explain the recommendation for ${panel.name} in simple words`)}>✦ Ask AI about this</button></div>
      {rec && rec.current_loss_pct != null && (
        <div className="sumstrip" aria-label="Summary">
          <span><small>Working at</small><b>{(100 - rec.current_loss_pct).toFixed(1)}%</b></span>
          <span><small>Risk</small><RiskBadge risk={rec.risk_class} /></span>
          <span><small>Advice</small><Decision d={rec.decision} /></span>
          <span><small>How sure are we?</small><b>{Math.round((rec.confidence || 0) * 100)}%</b></span>
        </div>)}
      <div className="tabs" role="tablist" aria-label="Panel sections">
        {[['decision', '🎯 Should I clean?'], ['loss', '🌡 Why is power lost?'], ['rain', '🌧 Rain plan'], ['trends', '📈 History']].map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>))}
      </div>
      <Err e={err} />
      {tab === 'loss' && <LossBreakdown panelId={panel.panel_id} />}
      {tab === 'rain' && rec && <RainScheduler rec={rec} panelId={panel.panel_id} horizon={horizon} />}
      {tab === 'decision' && rec && (
        <section className={`card hero r-${(rec.risk_class || 'none').toLowerCase()}`} aria-label="Recommendation">
          <div className="row between wrap">
            <div>
              <small className="muted">Recommendation (estimate)</small>
              <div className="row gap center"><Decision d={rec.decision} />
                {rec.window_start && <strong>Window: {fmt.date(rec.window_start)} – {fmt.date(rec.window_end)}</strong>}</div>
            </div>
            <div className="row gap"><RiskBadge risk={rec.risk_class} />
              <Badge>Confidence {Math.round((rec.confidence || 0) * 100)}%</Badge>
              <Badge tone={(rec.data_quality ?? 1) < 0.8 ? 'warn' : ''}>Data quality {Math.round((rec.data_quality ?? 0) * 100)}%</Badge>
              <Badge>Model {rec.model_version || '—'}</Badge></div>
          </div>
          <div className="hero-body"><Gauge value={rec.current_loss_pct} low={rec.assumptions.risk_thresholds_pct[0]} high={rec.assumptions.risk_thresholds_pct[1]} size={190} /><p className="reason">{rec.reason}</p></div>
          {rec.value_rs != null && (
            <div className="tiles">
              <div className="t-sun"><small>☀ Estimated loss today</small><b><CountUp value={rec.current_loss_pct} suffix="%" /></b></div>
              <div className="t-sky"><small>⏭ Predicted tomorrow</small><b><CountUp value={rec.predicted_loss_pct} suffix="%" /></b></div>
              <div className="t-leaf"><small>⚡ Recoverable energy</small><b><CountUp value={rec.recovered_kwh} decimals={0} suffix=" kWh" /></b></div>
              <div className="t-coin"><small>₹ Value vs cost</small><b>{fmt.rs(rec.value_rs)} <span className="muted">vs {fmt.rs(rec.cost_rs)}</span></b>
                <div className="meter" aria-hidden><i style={{ width: ratio * 100 + '%' }} className={rec.value_rs >= rec.cost_rs ? 'ok' : ''} /><u /></div></div>
            </div>
          )}
          {rec.warnings?.map((w, i) => <p key={i} className="warnline">⚠ {w}</p>)}
          <div className="row gap center wrap">
            <label className="inline">Look-ahead
              <select value={horizon} onChange={e => { setHorizon(+e.target.value); run(+e.target.value) }}>
                {[3, 7, 10, 14].map(d => <option key={d} value={d}>{d} days</option>)}
              </select></label>
            <button onClick={() => run().then(() => toast('Recommendation refreshed'))} disabled={busy}>{busy ? 'Updating…' : 'Refresh'}</button>
          </div>
          <details><summary>Assumptions used</summary>
            <ul className="assump">
              <li>Tariff: Rs {rec.assumptions.tariff_rs_per_kwh}/kWh · Cleaning cost: {fmt.rs(rec.assumptions.cleaning_cost_rs)} · Break-even: {Math.round(rec.assumptions.breakeven_kwh)} kWh</li>
              <li>Rain threshold: {rec.assumptions.rain_threshold_mm} mm · Risk bands: Low &lt; {rec.assumptions.risk_thresholds_pct[0]}%, High &gt; {rec.assumptions.risk_thresholds_pct[1]}%</li>
              <li>Soiling build-up ≈ {rec.assumptions.soiling_rate_pp_per_day} pp/day · Clean output ≈ {rec.assumptions.expected_clean_kwh_per_day} kWh/day · Payback horizon {rec.assumptions.payback_horizon_days} days</li>
              <li>Rain forecast source: {rec.assumptions.rain_forecast_source}</li>
              <li>{rec.assumptions.note}</li>
            </ul></details>
          <p className="muted small">🛈 {rec.safety_note}</p>
        </section>
      )}
      {tab === 'decision' && rec && <WhatIf rec={rec} />}
      {tab === 'trends' && rec?.projection?.length > 0 && (
        <section className="card"><LineChart title="Forecast: estimated loss if not cleaned vs if cleaned (pp)" unit="%" labels={rec.projection.map(p => p.date)}
          series={[{ name: 'No cleaning', color: 'var(--c-bad)', values: rec.projection.map(p => p.no_clean) },
                   { name: 'If cleaned', color: 'var(--c-ok)', values: rec.projection.map(p => p.if_cleaned), dash: '5 4' }]} />
          <p className="muted small">Rain forecast (mm): {rec.projection.filter(p => p.rain_mm > 0).map(p => `${p.date.slice(5)}: ${p.rain_mm}`).join(' · ') || 'none in the next two weeks'}</p></section>
      )}
      {tab === 'trends' && series && (<div className="seg" role="group" aria-label="Chart range">{[30, 90, 180, 365].map(d => <button key={d} className={range === d ? 'on' : ''} onClick={() => setRange(d)}>{d}d</button>)}</div>)}
      {tab === 'trends' && series && (
        <section className="grid two">
          <div className="card"><LineChart title="Measured vs expected clean output (kWh/day)" labels={view.map(s => s.date)} markers={cleaned}
            series={[{ name: 'Expected (clean)', color: 'var(--c-muted)', values: view.map(s => s.expected_kwh) },
                     { name: 'Measured', color: 'var(--c-accent)', values: view.map(s => s.measured_kwh) }]} /></div>
          <div className="card"><LineChart title="Estimated soiling loss" unit="%" labels={view.map(s => s.date)} markers={cleaned}
            series={[{ name: 'Loss (estimate)', color: 'var(--c-bad)', values: view.map(s => s.loss_pct) }]} /></div>
        </section>
      )}
    </>
  )
}
