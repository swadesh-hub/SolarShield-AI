import React from 'react'

export const RISK_TEXT = { Low: 'Low risk', Medium: 'Medium risk', High: 'High risk' }

/** Risk is shown with colour AND text/icon so it is not conveyed by colour alone. */
export function RiskBadge({ risk }) {
  if (!risk) return <span className="risk none">No estimate</span>
  const icon = { Low: '●', Medium: '▲', High: '■' }[risk]
  return <span className={`risk ${risk.toLowerCase()}`}><b aria-hidden>{icon}</b> {RISK_TEXT[risk]}</span>
}

export function Decision({ d }) {
  const map = { clean: ['Clean', 'clean'], wait: ['Wait', 'wait'], insufficient_data: ['Insufficient data', 'none'] }
  const [t, c] = map[d] || ['—', 'none']
  return <span className={`decision ${c}`}>{t}</span>
}

export function Badge({ children, tone }) { return <span className={`badge ${tone || ''}`}>{children}</span> }

export function Err({ e }) { return e ? <p className="error" role="alert">{e}</p> : null }

export function Loading({ what = 'data' }) { return <p className="muted">Loading {what}…</p> }
