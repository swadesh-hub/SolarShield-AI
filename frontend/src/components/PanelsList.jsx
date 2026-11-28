import React, { useEffect, useState } from 'react'
import { api, fmt } from '../api.js'
import Gauge from './Gauge.jsx'
import { RiskBadge, Decision, Badge, Err, Loading } from './Common.jsx'

export default function PanelsList({ onOpen }) {
  const [panels, setPanels] = useState(null)
  const [err, setErr] = useState('')
  const [filter, setFilter] = useState('All')
  const [sort, setSort] = useState('loss')
  useEffect(() => { api('/panels').then(setPanels).catch(e => setErr(e.message)) }, [])
  if (err) return <Err e={err} />
  if (!panels) return <Loading what="panels" />
  if (!panels.length) return <p className="muted">No panels are assigned to your account.</p>
  const shown = panels.filter(p => filter === 'All' || p.risk_class === filter)
    .sort((a, b) => (sort === 'name' ? a.name.localeCompare(b.name) : (b.current_loss_pct ?? -1) - (a.current_loss_pct ?? -1)))
  const count = r => panels.filter(p => r === 'All' || p.risk_class === r).length
  return (
    <>
      <div className="row between wrap center"><h2 className="sr-only">Panels</h2>
        <div className="row gap wrap center">
          <div className="seg" role="group" aria-label="Filter by risk">{['All', 'High', 'Medium', 'Low'].map(r => <button key={r} className={filter === r ? 'on' : ''} onClick={() => setFilter(r)}>{r} ({count(r)})</button>)}</div>
          <select value={sort} onChange={e => setSort(e.target.value)} aria-label="Sort"><option value="loss">Sort: highest loss</option><option value="name">Sort: name</option></select>
        </div></div>
      {!shown.length && <p className="muted">No panels match this filter.</p>}
      <div className="grid cards">
        {shown.map(p => (
          <button key={p.panel_id} className={`card panel-card r-${(p.risk_class || 'none').toLowerCase()}`} onClick={() => onOpen(p)}>
            <div className="row between"><strong>{p.name}</strong><RiskBadge risk={p.risk_class} /></div>
            <small className="muted">{p.site_name} · {p.capacity_kwp} kWp</small>
            <div className="gauge-row"><Gauge value={p.current_loss_pct} /><div><div className="muted small">estimated loss today</div><div className="muted small">tomorrow ≈ <b>{fmt.pct(p.predicted_loss_pct)}</b></div></div></div>
            <div className="row between"><Decision d={p.decision} /><span className="muted">Latest data: {fmt.date(p.latest_data)}</span></div>
            <div className="row gap">
              {p.confidence != null && <Badge>Confidence {Math.round(p.confidence * 100)}%</Badge>}
              {p.data_quality != null && <Badge tone={p.data_quality < 0.8 ? 'warn' : ''}>Data quality {Math.round(p.data_quality * 100)}%</Badge>}
              {p.fallback && <Badge tone="warn">Baseline model</Badge>}
            </div>
          </button>
        ))}
      </div>
      <p className="muted small">All loss figures are estimates inferred from output and weather data, not dust measurements.</p>
    </>
  )
}
