const KEY = 'solarshield_session'

export const session = {
  get() { try { return JSON.parse(sessionStorage.getItem(KEY)) } catch { return null } },
  set(v) { try { sessionStorage.setItem(KEY, JSON.stringify(v)) } catch { /* ignore */ } },
  clear() { try { sessionStorage.removeItem(KEY) } catch { /* ignore */ } },
}

let onAuthLost = () => {}
export const setAuthLostHandler = f => { onAuthLost = f }

export async function api(path, { method = 'GET', body, form, raw } = {}) {
  const s = session.get()
  const headers = {}
  if (s?.token) headers.Authorization = `Bearer ${s.token}`
  let payload
  if (form) payload = form
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body) }
  const res = await fetch(`/api${path}`, { method, headers, body: payload })
  if (res.status === 401 && s?.token) { session.clear(); onAuthLost() }
  if (raw && res.ok) return res
  let data = null
  try { data = await res.json() } catch { /* no body */ }
  if (!res.ok) {
    const d = data?.detail
    let msg = typeof d === 'string' ? d : d?.message || 'Request failed'
    const errs = data?.errors || d?.errors
    if (errs?.length) msg += ': ' + errs.map(e => (e.field ? e.field + ' - ' : '') + (e.message || e)).join('; ')
    const err = new Error(msg)
    err.status = res.status
    throw err
  }
  return data
}

export const fmt = {
  rs: v => (v == null ? '—' : 'Rs ' + Math.round(v).toLocaleString('en-IN')),
  kwh: v => (v == null ? '—' : Math.round(v).toLocaleString('en-IN') + ' kWh'),
  pct: (v, d = 1) => (v == null ? '—' : Number(v).toFixed(d) + '%'),
  date: s => (s ? new Date(s).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—'),
  dt: s => (s ? new Date(s + (s.endsWith('Z') ? '' : 'Z')).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—'),
}

export const ROLE_LABEL = {
  operator: 'Plant Operator', maintenance: 'Maintenance Team', manager: 'O&M / Asset Manager',
  owner: 'Rooftop / Commercial Owner', admin: 'System Administrator',
}
