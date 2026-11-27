import React, { useRef, useState } from 'react'

/** Dependency-free SVG line chart with a hover crosshair + tooltip. series: [{name, color, values, dash?}] */
export default function LineChart({ labels, series, height = 220, unit = '', markers = [], yMin, yMax, title }) {
  const W = 720, H = height, pad = { l: 44, r: 12, t: 12, b: 26 }
  const [hover, setHover] = useState(null)
  const ref = useRef(null)
  const all = series.flatMap(s => s.values).filter(v => v != null && !Number.isNaN(v))
  if (!all.length) return <p className="muted">No data to chart.</p>
  const lo = yMin ?? Math.min(0, ...all)
  let hi = yMax ?? Math.max(...all)
  if (hi === lo) hi = lo + 1
  hi = hi + (hi - lo) * 0.05
  const n = labels.length
  const x = i => pad.l + (n <= 1 ? 0 : (i / (n - 1)) * (W - pad.l - pad.r))
  const y = v => pad.t + (1 - (v - lo) / (hi - lo)) * (H - pad.t - pad.b)
  const path = vals => {
    let d = '', pen = false
    vals.forEach((v, i) => {
      if (v == null || Number.isNaN(v)) { pen = false; return }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`
      pen = true
    })
    return d
  }
  const ticks = Array.from({ length: 5 }, (_, i) => lo + ((hi - lo) * i) / 4)
  const xt = [0, Math.floor(n / 3), Math.floor((2 * n) / 3), n - 1].filter((v, i, a) => a.indexOf(v) === i)

  function move(e) {
    const r = ref.current.getBoundingClientRect()
    const px = ((e.clientX - r.left) / r.width) * W
    const i = Math.round(((px - pad.l) / (W - pad.l - pad.r)) * (n - 1))
    setHover(Math.max(0, Math.min(n - 1, i)))
  }
  const fmtV = v => (v == null ? '—' : (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2)) + unit)
  const leftPct = hover != null ? (x(hover) / W) * 100 : 0

  return (
    <figure className="chart">
      {title && <figcaption>{title}</figcaption>}
      <div className="chart-box">
        <svg ref={ref} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title || 'chart'}
          onMouseMove={move} onMouseLeave={() => setHover(null)} onTouchMove={e => move(e.touches[0])} onTouchEnd={() => setHover(null)}>
          {ticks.map((t, i) => (
            <g key={i}>
              <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} className="grid" />
              <text x={pad.l - 6} y={y(t) + 4} textAnchor="end" className="axis">{t.toFixed(t > 100 ? 0 : 1)}{unit}</text>
            </g>
          ))}
          {xt.map(i => <text key={i} x={x(i)} y={H - 8} textAnchor="middle" className="axis">{labels[i]?.slice(5)}</text>)}
          {markers.map(i => <line key={'m' + i} x1={x(i)} x2={x(i)} y1={pad.t} y2={H - pad.b} className="marker" />)}
          {series.map(s => <path key={s.name} d={path(s.values)} fill="none" stroke={s.color} strokeWidth="2" strokeDasharray={s.dash} className="draw" />)}
          {hover != null && (
            <g>
              <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} className="cross" />
              {series.map(s => s.values[hover] != null && <circle key={s.name} cx={x(hover)} cy={y(s.values[hover])} r="4" fill={s.color} stroke="var(--card)" strokeWidth="2" />)}
            </g>
          )}
        </svg>
        {hover != null && (
          <div className="tip" style={{ left: `${leftPct}%`, transform: leftPct > 60 ? 'translateX(-105%)' : 'translateX(8px)' }}>
            <b>{labels[hover]}</b>
            {series.map(s => <div key={s.name}><i style={{ background: s.color }} />{s.name}: {fmtV(s.values[hover])}</div>)}
            {markers.includes(hover) && <div>🧼 Cleaning recorded</div>}
          </div>
        )}
      </div>
      <div className="legend">
        {series.map(s => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}
        {markers.length > 0 && <span><i className="mk" />cleaning</span>}
      </div>
    </figure>
  )
}
