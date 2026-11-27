import React, { useEffect, useState } from 'react'
import { fmt } from '../api.js'

/** Live what-if: drag tariff / cleaning cost and see BR-1 (value >= cost) flip instantly. Uses the recommendation's recoverable kWh. */
export default function WhatIf({ rec }) {
  const a = rec.assumptions
  const [tariff, setTariff] = useState(a.tariff_rs_per_kwh)
  const [cost, setCost] = useState(a.cleaning_cost_rs)
  useEffect(() => { setTariff(a.tariff_rs_per_kwh); setCost(a.cleaning_cost_rs) }, [a.tariff_rs_per_kwh, a.cleaning_cost_rs])
  if (rec.recovered_kwh == null) return null
  const value = rec.recovered_kwh * tariff
  const worth = value >= cost
  const breakeven = tariff > 0 ? cost / tariff : Infinity
  const blocked = rec.decision === 'wait' && rec.reason?.includes('rain')
  const pct = Math.min(100, (value / (cost || 1)) * 50)
  return (
    <section className="card whatif" aria-label="What-if simulator">
      <div className="row between wrap center"><h3>What-if: costs &amp; tariff</h3>
        <button onClick={() => { setTariff(a.tariff_rs_per_kwh); setCost(a.cleaning_cost_rs) }}>Reset</button></div>
      <p className="muted small">Drag the sliders to see when cleaning would start to pay off. Nothing is saved — change real values in Settings.</p>
      <div className="grid fields">
        <label>Tariff: <b>Rs {tariff.toFixed(1)}/kWh</b>
          <input type="range" min="1" max="15" step="0.5" value={tariff} onChange={e => setTariff(+e.target.value)} /></label>
        <label>Cleaning cost: <b>{fmt.rs(cost)}</b>
          <input type="range" min="500" max="8000" step="100" value={cost} onChange={e => setCost(+e.target.value)} /></label>
      </div>
      <div className="whatif-out">
        <div className={`verdict ${worth && !blocked ? 'yes' : 'no'}`}>{worth ? (blocked ? 'Pays off, but rain is forecast — wait' : 'Clean — pays off') : 'Wait — costs more than it saves'}</div>
        <div className="meter big" aria-hidden><i style={{ width: pct + '%' }} className={worth ? 'ok' : ''} /><u /></div>
        <p className="muted small">{fmt.kwh(rec.recovered_kwh)} recovered × Rs {tariff.toFixed(1)} = <b>{fmt.rs(value)}</b> vs cost {fmt.rs(cost)} · break-even {Math.round(breakeven)} kWh</p>
      </div>
    </section>
  )
}
