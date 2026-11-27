import React, { useEffect, useRef, useState } from 'react'

/** Animated number that counts up to `value`. */
export function CountUp({ value, decimals = 1, suffix = '', prefix = '' }) {
  const [v, setV] = useState(0)
  const from = useRef(0)
  useEffect(() => {
    if (value == null) return
    const start = performance.now(), a = from.current, dur = 700
    let raf
    const tick = t => {
      const p = Math.min(1, (t - start) / dur), e = 1 - Math.pow(1 - p, 3)
      setV(a + (value - a) * e)
      if (p < 1) raf = requestAnimationFrame(tick); else from.current = value
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [value])
  if (value == null) return <>—</>
  return <>{prefix}{v.toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}{suffix}</>
}

/** Semicircle gauge for estimated loss (%), coloured by the Low / Medium / High risk bands. */
export default function Gauge({ value, low = 3, high = 8, max = 15, size = 150, label = 'est. loss' }) {
  const [shown, setShown] = useState(0)
  useEffect(() => { const t = setTimeout(() => setShown(value ?? 0), 60); return () => clearTimeout(t) }, [value])
  const r = 54, cx = 70, cy = 70
  const pt = (frac) => { const a = Math.PI * (1 - frac); return [cx + r * Math.cos(a), cy - r * Math.sin(a)] }
  const arc = (f0, f1) => { const [x0, y0] = pt(f0), [x1, y1] = pt(f1); return `M${x0},${y0} A${r},${r} 0 0 1 ${x1},${y1}` }
  const frac = Math.min(1, Math.max(0, shown / max))
  const [nx, ny] = pt(frac)
  const color = value == null ? 'var(--muted)' : value < low ? 'var(--low)' : value > high ? 'var(--high)' : 'var(--med)'
  const lf = low / max, hf = Math.min(1, high / max)
  return (
    <svg className="gauge" viewBox="0 0 140 92" width={size} role="img" aria-label={`${label} ${value ?? 'unknown'} percent`}>
      <path d={arc(0, lf)} className="g-low" /><path d={arc(lf, hf)} className="g-med" /><path d={arc(hf, 1)} className="g-high" />
      <line x1={cx} y1={cy} x2={nx} y2={ny} stroke={color} strokeWidth="3.5" strokeLinecap="round" style={{ transition: 'all .8s cubic-bezier(.2,.9,.3,1.2)' }} />
      <circle cx={cx} cy={cy} r="5.5" fill={color} />
      <text x={cx} y="88" textAnchor="middle" className="g-val" fill={color}>{value == null ? '—' : value.toFixed(1) + '%'}</text>
    </svg>
  )
}
