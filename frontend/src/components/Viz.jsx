import React, { useState } from 'react'

/** Donut chart with hover highlight. parts: [{label, value, color, note?}] */
export function Donut({ parts, size = 210, center }) {
  const [hi, setHi] = useState(null)
  const total = parts.reduce((a, p) => a + Math.max(0, p.value), 0) || 1
  const R = 38, C = 2 * Math.PI * R
  let acc = 0
  return (
    <div className="donut-wrap">
      <div className="donut" style={{ width: size, height: size }}>
        <svg viewBox="0 0 100 100" width={size} height={size} role="img" aria-label={parts.map(p => `${p.label} ${(p.value / total * 100).toFixed(1)}%`).join(', ')}>
          <circle cx="50" cy="50" r={R} fill="none" stroke="var(--line)" strokeWidth="13" />
          {parts.map((p, i) => {
            const len = Math.max(0, p.value) / total * C
            const el = (
              <circle key={p.label} cx="50" cy="50" r={R} fill="none" stroke={p.color} strokeWidth={hi === i ? 16 : 13}
                strokeDasharray={`${len} ${C - len}`} strokeDashoffset={-acc} transform="rotate(-90 50 50)"
                style={{ transition: 'stroke-width .15s, stroke-dasharray .8s' }} onMouseEnter={() => setHi(i)} onMouseLeave={() => setHi(null)} />
            )
            acc += len
            return el
          })}
        </svg>
        <div className="donut-center">
          {hi != null ? <><b>{(parts[hi].value / total * 100).toFixed(1)}%</b><small>{parts[hi].label}</small></> : center}
        </div>
      </div>
      <ul className="donut-legend">
        {parts.map((p, i) => (
          <li key={p.label} className={hi === i ? 'on' : ''} onMouseEnter={() => setHi(i)} onMouseLeave={() => setHi(null)}>
            <i style={{ background: p.color }} /><span>{p.label}</span><b>{(p.value / total * 100).toFixed(1)}%</b>
            {p.note && <small>{p.note}</small>}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Stacked daily bars with hover tooltip. rows: [{date, ...}], keys: [{key,label,color}] stacked bottom -> top. */
export function StackedBars({ rows, keys, height = 230, unit = ' kWh', title }) {
  const [hover, setHover] = useState(null)
  const W = 720, H = height, pad = { l: 46, r: 8, t: 10, b: 24 }
  if (!rows.length) return <p className="muted">No data.</p>
  const tot = r => keys.reduce((a, k) => a + (r[k.key] || 0), 0)
  const max = Math.max(...rows.map(tot)) * 1.05
  const bw = (W - pad.l - pad.r) / rows.length
  const y = v => pad.t + (1 - v / max) * (H - pad.t - pad.b)
  const ticks = [0, 0.25, 0.5, 0.75, 1].map(f => f * max)
  const r = hover != null ? rows[hover] : null
  return (
    <figure className="chart">
      {title && <figcaption>{title}</figcaption>}
      <div className="chart-box">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title} onMouseLeave={() => setHover(null)}>
          {ticks.map((t, i) => <g key={i}><line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} className="grid" /><text x={pad.l - 6} y={y(t) + 4} textAnchor="end" className="axis">{Math.round(t)}</text></g>)}
          {rows.map((row, i) => {
            let acc = 0
            return (
              <g key={row.date} onMouseEnter={() => setHover(i)}>
                <rect x={pad.l + i * bw} y={pad.t} width={bw} height={H - pad.t - pad.b} fill="transparent" />
                {keys.map(k => {
                  const v = row[k.key] || 0, y1 = y(acc + v), y0 = y(acc)
                  acc += v
                  return <rect key={k.key} x={pad.l + i * bw + bw * 0.12} y={y1} width={Math.max(1, bw * 0.76)} height={Math.max(0, y0 - y1)} fill={k.color} opacity={hover == null || hover === i ? 1 : 0.45} rx="1" />
                })}
              </g>
            )
          })}
          {[0, Math.floor(rows.length / 2), rows.length - 1].map(i => <text key={i} x={pad.l + i * bw + bw / 2} y={H - 7} textAnchor="middle" className="axis">{rows[i].date.slice(5)}</text>)}
        </svg>
        {r && (
          <div className="tip" style={{ left: `${((pad.l + hover * bw + bw / 2) / W) * 100}%`, transform: hover > rows.length * 0.6 ? 'translateX(-105%)' : 'translateX(8px)' }}>
            <b>{r.date}</b>{r.temperature_c != null && <div>🌡 {r.temperature_c}°C</div>}
            {[...keys].reverse().map(k => <div key={k.key}><i style={{ background: k.color }} />{k.label}: {(r[k.key] || 0).toFixed(1)}{unit}</div>)}
          </div>
        )}
      </div>
      <div className="legend">{keys.map(k => <span key={k.key}><i style={{ background: k.color }} />{k.label}</span>)}</div>
    </figure>
  )
}

/** Horizontal comparison bars (e.g. fixed schedule vs actual). */
export function CompareBar({ label, value, max, color, suffix = '' }) {
  return (
    <div className="cmp">
      <div className="row between"><span>{label}</span><b>{Math.round(value).toLocaleString('en-IN')}{suffix}</b></div>
      <div className="cmp-track"><i style={{ width: Math.min(100, (value / (max || 1)) * 100) + '%', background: color }} /></div>
    </div>
  )
}

/** Area chart: solid gradient area (actual) + dotted line (target/expected), hover tooltip. */
export function AreaChart({ labels, actual, target, height = 150, unit = '' }) {
  const [hover, setHover] = useState(null)
  const W = 520, H = height, pad = { l: 6, r: 6, t: 10, b: 20 }
  const all = [...actual, ...(target || [])].filter(v => v != null)
  if (!all.length) return <p className="muted">No data.</p>
  const max = Math.max(...all) * 1.08, n = labels.length
  const x = i => pad.l + (n <= 1 ? 0 : (i / (n - 1)) * (W - pad.l - pad.r))
  const y = v => pad.t + (1 - v / max) * (H - pad.t - pad.b)
  const smooth = vals => {
    const pts = vals.map((v, i) => (v == null ? null : [x(i), y(v)])).filter(Boolean)
    if (pts.length < 2) return ''
    let d = `M${pts[0][0]},${pts[0][1]}`
    for (let i = 1; i < pts.length; i++) { const [x0, y0] = pts[i - 1], [x1, y1] = pts[i], cx = (x0 + x1) / 2; d += ` C${cx},${y0} ${cx},${y1} ${x1},${y1}` }
    return d
  }
  const line = smooth(actual)
  const firstX = x(actual.findIndex(v => v != null)), lastX = x(actual.length - 1 - [...actual].reverse().findIndex(v => v != null))
  const move = e => {
    const r = e.currentTarget.getBoundingClientRect()
    setHover(Math.max(0, Math.min(n - 1, Math.round(((e.clientX - r.left) / r.width * W - pad.l) / (W - pad.l - pad.r) * (n - 1)))))
  }
  const ticks = [0, Math.floor(n / 4), Math.floor(n / 2), Math.floor(3 * n / 4), n - 1]
  return (
    <div className="chart-box">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Energy production" onMouseMove={move} onMouseLeave={() => setHover(null)} className="area">
        <defs><linearGradient id="agrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="var(--c-ok)" stopOpacity=".38" /><stop offset="1" stopColor="var(--c-ok)" stopOpacity="0" /></linearGradient>
          <linearGradient id="lgrad" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#7bc043" /><stop offset=".6" stopColor="#f4b400" /><stop offset="1" stopColor="#f26a21" /></linearGradient></defs>
        {[0.25, 0.5, 0.75].map(f => <line key={f} x1={pad.l} x2={W - pad.r} y1={pad.t + f * (H - pad.t - pad.b)} y2={pad.t + f * (H - pad.t - pad.b)} className="grid" />)}
        {line && <path d={`${line} L${lastX},${H - pad.b} L${firstX},${H - pad.b} Z`} fill="url(#agrad)" />}
        {target && <path d={smooth(target)} fill="none" stroke="var(--muted)" strokeWidth="1.6" strokeDasharray="3 4" />}
        {line && <path d={line} fill="none" stroke="url(#lgrad)" strokeWidth="2.6" strokeLinecap="round" />}
        {ticks.map(i => <text key={i} x={x(i)} y={H - 5} textAnchor={i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'} className="axis">{labels[i]}</text>)}
        {hover != null && actual[hover] != null && <g><line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} className="cross" /><circle cx={x(hover)} cy={y(actual[hover])} r="4.5" fill="var(--card)" stroke="#f4b400" strokeWidth="2.5" /></g>}
      </svg>
      {hover != null && (
        <div className="tip" style={{ left: `${x(hover) / W * 100}%`, transform: hover > n * 0.6 ? 'translateX(-105%)' : 'translateX(8px)' }}>
          <b>{labels[hover]}</b><div>Produced: {actual[hover] == null ? '—' : Math.round(actual[hover]).toLocaleString('en-IN')}{unit}</div>
          {target && <div className="muted">Clean-panel target: {target[hover] == null ? '—' : Math.round(target[hover]).toLocaleString('en-IN')}{unit}</div>}</div>)}
    </div>
  )
}

/** Semicircle tick gauge (like a speedometer). value 0-100. */
export function TickGauge({ value, ticks = 44, size = 230 }) {
  const cx = 110, cy = 112, r1 = 78, r2 = 98, on = Math.round((Math.max(0, Math.min(100, value)) / 100) * ticks)
  const col = f => (f < 0.5 ? `hsl(${100 - f * 40},65%,50%)` : `hsl(${80 - (f - 0.5) * 110},85%,52%)`)
  return (
    <svg viewBox="0 0 220 124" width={size} role="img" aria-label={`Performance ${value.toFixed(1)} percent`}>
      {Array.from({ length: ticks }, (_, i) => {
        const f = i / (ticks - 1), a = Math.PI * (1 - f), c = Math.cos(a), s = Math.sin(a)
        return <line key={i} x1={cx + r1 * c} y1={cy - r1 * s} x2={cx + r2 * c} y2={cy - r2 * s} stroke={i < on ? col(f) : 'rgba(255,255,255,.28)'} strokeWidth="3" strokeLinecap="round" style={{ transition: 'stroke .6s' }} />
      })}
    </svg>
  )
}
