import React, { useEffect, useState } from 'react'
import { api, fmt } from '../api.js'
import { Donut, StackedBars } from './Viz.jsx'
import { CountUp } from './Gauge.jsx'
import { Err, Loading } from './Common.jsx'

/** Feature 2: thermal (heat) vs soiling (dust) loss breakdown - XGBoost-corrected physics. */
export default function LossBreakdown({ panelId }) {
  const [days, setDays] = useState(90)
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { setD(null); setErr(''); api(`/panels/${panelId}/loss-breakdown?days=${days}`).then(setD).catch(e => setErr(e.message)) }, [panelId, days])
  if (err) return <Err e={err} />
  if (!d) return <Loading what="loss breakdown" />
  const s = d.summary
  const bars = d.series.slice(-Math.min(d.series.length, 60))
  const keys = [{ key: 'delivered_kwh', label: 'Delivered', color: 'var(--c-ok)' }, { key: 'soiling_kwh', label: 'Dust loss', color: 'var(--c-dust)' }, { key: 'thermal_kwh', label: 'Heat loss', color: 'var(--c-heat)' }]
  const tone = s.last7_soiling_share_pct < 30 ? 'heat' : s.last7_soiling_share_pct < 60 ? 'mix' : 'dust'
  return (
    <>
      <div className="row between wrap center"><h3 className="sec">Where is the power going?</h3>
        <div className="seg" role="group" aria-label="Period">{[30, 90, 180, 365].map(x => <button key={x} className={days === x ? 'on' : ''} onClick={() => setDays(x)}>{x}d</button>)}</div></div>
      <div className={`banner ${tone}`}><span className="bicon" aria-hidden>{tone === 'heat' ? '🌡' : tone === 'mix' ? '⚖' : '🌫'}</span><div><b>{d.insight}</b>
        <div className="small">Only the dust part (<b>{s.recoverable_share_pct}%</b> of all losses over this period) can be recovered by cleaning.</div></div></div>
      <section className="card split">
        <Donut size={220} parts={[{ label: 'Delivered', value: s.delivered_kwh, color: 'var(--c-ok)' }, { label: 'Dust loss', value: s.soiling_loss_kwh, color: 'var(--c-dust)', note: 'recoverable' },
          { label: 'Heat loss', value: s.thermal_loss_kwh, color: 'var(--c-heat)', note: 'not recoverable' }]}
          center={<><b><CountUp value={100 - s.thermal_loss_pct - s.soiling_loss_pct} decimals={1} suffix="%" /></b><small>of potential delivered</small></>} />
        <div className="tiles two">
          <div className="t-heat"><small>🌡 Heat loss</small><b><CountUp value={s.thermal_loss_pct} decimals={2} suffix="%" /></b><span>{fmt.kwh(s.thermal_loss_kwh)} · {fmt.rs(s.thermal_loss_rs)}</span></div>
          <div className="t-dust"><small>🌫 Dust loss</small><b><CountUp value={s.soiling_loss_pct} decimals={2} suffix="%" /></b><span>{fmt.kwh(s.soiling_loss_kwh)} · {fmt.rs(s.soiling_loss_rs)}</span></div>
          <div className="t-leaf"><small>♻ Recoverable by cleaning</small><b><CountUp value={s.recoverable_share_pct} decimals={0} suffix="%" /></b><span>of total losses</span></div>
          <div className="t-sky"><small>Last 7 days: dust share</small><b><CountUp value={s.last7_soiling_share_pct} decimals={0} suffix="%" /></b><span>rest is heat</span></div>
        </div>
      </section>
      <section className="card"><StackedBars title={`Daily energy accounting, last ${bars.length} valid days (kWh)`} rows={bars} keys={keys} /></section>
      <details className="card"><summary>How is this calculated?</summary>
        <ul className="assump">
          <li>Potential = capacity × irradiance × {d.assumptions.sun_hours} sun-hours. Heat loss = potential minus what a <i>clean</i> panel would deliver at that temperature (cell temp from ambient + irradiance, {d.assumptions.temp_coefficient_pct_per_c}%/°C).</li>
          <li>An <b>XGBoost</b> model corrects the physics using {d.model.clean_days_used} clean days (soon after cleaning or heavy rain). On held-out clean days its error in performance ratio was {d.model.mae_hybrid_pr} vs {d.model.mae_physics_only_pr} for physics alone.</li>
          <li>Dust loss = clean-panel output minus measured output. {d.note}</li>
        </ul></details>
    </>
  )
}
