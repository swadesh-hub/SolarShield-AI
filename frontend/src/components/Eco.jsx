import React, { useEffect, useState } from 'react'
import { api, fmt } from '../api.js'
import { CountUp } from './Gauge.jsx'
import { CompareBar } from './Viz.jsx'
import { Err, Loading } from './Common.jsx'

/** Feature 3 (part 2): Eco-impact tracker - Rs, water (L) and CO2 saved vs a fixed 14-day schedule. */
export default function Eco({ panels }) {
  const sites = [...new Map(panels.map(p => [p.site_id, p.site_name]))]
  const [site, setSite] = useState(sites[0]?.[0])
  const [days, setDays] = useState(365)
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    setD(null); setErr('')
    const to = new Date().toISOString().slice(0, 10), from = new Date(Date.now() - days * 864e5).toISOString().slice(0, 10)
    api(`/eco?site_id=${site}&from=${from}&to=${to}`).then(setD).catch(e => setErr(e.message))
  }, [site, days])
  const maxM = d ? Math.max(1, ...d.by_month.map(m => Math.max(m.baseline, m.actual))) : 1
  return (
    <>
      <div className="row between wrap center"><h2 className="sr-only">Eco impact</h2>
        <div className="row gap wrap center">
          <select value={site} onChange={e => setSite(+e.target.value)} aria-label="Site">{sites.map(([id, n]) => <option key={id} value={id}>{n}</option>)}</select>
          <div className="seg" role="group" aria-label="Period">{[[30, '30d'], [90, '90d'], [180, '6m'], [365, '1y']].map(([x, l]) => <button key={x} className={days === x ? 'on' : ''} onClick={() => setDays(x)}>{l}</button>)}</div></div></div>
      <Err e={err} />
      {!d && !err && <Loading what="eco impact" />}
      {d && (
        <>
          <p className="muted">Compared with washing on a fixed {d.assumptions.baseline.replace('fixed ', '')} - fewer, better-timed washes.</p>
          <div className="eco-hero">
            <div className="eco money"><span className="ei" aria-hidden>₹</span><small>Money saved</small><b><CountUp value={d.money.total_rs} decimals={0} prefix="₹ " /></b>
              <em>{fmt.rs(d.money.cleaning_cost_avoided_rs)} fewer washes + {fmt.rs(d.money.wasted_washes_avoided_rs)} wasted washes avoided</em></div>
            <div className="eco water"><span className="ei" aria-hidden>💧</span><small>Water saved</small><b><CountUp value={d.water.total_l} decimals={0} suffix=" L" /></b>
              <em>{d.water.saved_l.toLocaleString('en-IN')} L from fewer washes + {d.water.postponed_by_rain_l.toLocaleString('en-IN')} L from rain delays</em></div>
            <div className="eco co2"><span className="ei" aria-hidden>🌍</span><small>CO₂ avoided</small><b><CountUp value={d.carbon.co2_saved_kg} decimals={0} suffix=" kg" /></b>
              <em>{d.carbon.energy_recovered_kwh.toLocaleString('en-IN')} kWh of clean energy recovered</em></div>
            <div className="eco trees"><span className="ei" aria-hidden>🌳</span><small>Trees-equivalent</small><b><CountUp value={d.carbon.trees_equivalent} decimals={1} /></b>
              <em>one tree absorbs ≈ {d.assumptions.kg_co2_per_tree_per_year} kg CO₂ per year</em></div>
          </div>
          <section className="grid two">
            <div className="card"><h3 className="sec">Washes: fixed schedule vs actual</h3>
              <CompareBar label="Fixed schedule (baseline)" value={d.cleanings.fixed_schedule_baseline} max={d.cleanings.fixed_schedule_baseline} color="var(--c-muted)" />
              <CompareBar label="Actual cleanings recorded" value={d.cleanings.actual} max={d.cleanings.fixed_schedule_baseline} color="var(--c-ok)" />
              <CompareBar label="Water: baseline" value={d.water.baseline_l} max={d.water.baseline_l} color="var(--c-muted)" suffix=" L" />
              <CompareBar label="Water: actual" value={d.water.actual_l} max={d.water.baseline_l} color="var(--c-rain)" suffix=" L" />
              <div className="badge-row"><span className="chip rain">🌧 {d.rain_delays.episodes} wash{d.rain_delays.episodes === 1 ? '' : 'es'} postponed by the 72 h rain rule</span>
                <span className="chip ok">{d.cleanings.avoided} fewer washes</span></div></div>
            <div className="card"><h3 className="sec">By month</h3>
              <div className="mbars">{d.by_month.map(m => (
                <div key={m.month} className="mb" title={`${m.month}: baseline ${m.baseline}, actual ${m.actual}`}>
                  <div className="mb-bars"><i className="base" style={{ height: m.baseline / maxM * 100 + '%' }} /><i className="act" style={{ height: m.actual / maxM * 100 + '%' }} /></div>
                  <small>{m.month.slice(0, 3)}</small></div>))}</div>
              <div className="legend"><span><i style={{ background: 'var(--c-muted)' }} />fixed 14-day schedule</span><span><i style={{ background: 'var(--c-ok)' }} />actual cleanings</span></div></div>
          </section>
          <details className="card"><summary>Assumptions &amp; honesty note</summary>
            <ul className="assump"><li>Water per wash: {d.assumptions.water_l_per_kwp_per_wash} L per kWp. Grid emission factor: {d.assumptions.grid_emission_kg_per_kwh} kg CO₂/kWh. Both are adjustable server settings.</li>
              <li>{d.assumptions.note}</li><li>Rain-delay figures count distinct postponed-wash episodes found in stored recommendations.</li></ul></details>
        </>)}
    </>
  )
}
