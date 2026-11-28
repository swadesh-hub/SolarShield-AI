import React, { useState } from 'react'
import { api, session } from '../api.js'
import { Err } from './Common.jsx'

const DEMO = [
  ['Plant Operator', 'operator@solarshield.ai', 'operator123'],
  ['Maintenance', 'maintenance@solarshield.ai', 'maint123'],
  ['Manager', 'manager@solarshield.ai', 'manager123'],
  ['Rooftop Owner', 'owner@solarshield.ai', 'owner123'],
  ['Admin', 'admin@solarshield.ai', 'admin123'],
]

export default function Login({ onLogin }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e, creds) {
    e?.preventDefault()
    const c = creds || { email, password }
    setBusy(true); setErr('')
    try {
      const r = await api('/auth/login', { method: 'POST', body: c })
      session.set({ token: r.access_token, user: r.user })
      onLogin(r.user)
    } catch (ex) { setErr(ex.message) } finally { setBusy(false) }
  }

  return (
    <main className="login">
      <form onSubmit={submit} className="card login-card">
        <img className="login-logo" src="/logo.png" alt="SolarShield AI" />
        <p className="muted">Predictive solar panel soiling &amp; maintenance</p>
        <label>Email<input type="email" value={email} onChange={e => setEmail(e.target.value)} required autoComplete="username" /></label>
        <label>Password<input type="password" value={password} onChange={e => setPassword(e.target.value)} required autoComplete="current-password" /></label>
        <Err e={err} />
        <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
        <details>
          <summary>Demo accounts</summary>
          <div className="demo">
            {DEMO.map(([n, e, p]) => <button type="button" key={e} onClick={() => submit(null, { email: e, password: p })}>{n}</button>)}
          </div>
        </details>
      </form>
    </main>
  )
}
