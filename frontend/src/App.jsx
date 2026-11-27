import React, { useEffect, useState } from 'react'
import { api, session, setAuthLostHandler, ROLE_LABEL } from './api.js'
import Login from './components/Login.jsx'
import Overview from './components/Overview.jsx'
import PanelDetail from './components/PanelDetail.jsx'
import { Alerts, History, Reports } from './components/Pages.jsx'
import Settings from './components/Settings.jsx'
import PhotoCheck from './components/PhotoCheck.jsx'
import ChatWidget from './components/ChatWidget.jsx'
import { ToastProvider } from './components/Toast.jsx'

const NAV = [['overview', 'Panels'], ['photo', '📷 Photo check'], ['alerts', 'Alerts'], ['history', 'Maintenance'], ['reports', 'Reports'], ['settings', 'Settings']]

export default function App() {
  const [user, setUser] = useState(() => session.get()?.user || null)
  const [page, setPage] = useState('overview')
  const [panel, setPanel] = useState(null)
  const [panels, setPanels] = useState([])
  const [prefill, setPrefill] = useState(null)
  const [theme, setTheme] = useState(() => { try { return localStorage.getItem('ss_theme') || '' } catch { return '' } })

  const [palette, setPalette] = useState(() => { try { return localStorage.getItem('ss_palette') || 'sunrise' } catch { return 'sunrise' } })
  useEffect(() => {
    document.documentElement.dataset.palette = palette
    try { localStorage.setItem('ss_palette', palette) } catch { /* ignore */ }
  }, [palette])
  useEffect(() => { setAuthLostHandler(() => setUser(null)) }, [])
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('ss_theme', theme) } catch { /* ignore */ }
  }, [theme])
  useEffect(() => { if (user) api('/panels').then(setPanels).catch(() => {}) }, [user])

  if (!user) return <Login onLogin={u => { setUser(u); setPage('overview'); setPanel(null) }} />
  const logout = () => { session.clear(); setUser(null) }
  const open = p => { setPanel(p); setPage('detail') }
  // the assistant is grounded in the panel being viewed; otherwise in the user's first panel
  const ctxPanel = panel || panels[0]

  return (
    <ToastProvider>
    <div className="shell">
      <header className="top">
        <strong className="brand">☀ SolarShield AI</strong>
        <nav aria-label="Main">
          {NAV.map(([k, l]) => <button key={k} className={page === k || (k === 'overview' && page === 'detail') ? 'active' : ''} onClick={() => { setPage(k); setPanel(null) }}>{l}</button>)}
        </nav>
        <div className="who">
          <div className="swatches" role="group" aria-label="Colour palette">{['sunrise', 'ocean', 'forest', 'violet'].map(p => <button key={p} title={p[0].toUpperCase() + p.slice(1)} aria-label={`${p} palette`} aria-pressed={palette === p} className={`sw sw-${p} ${palette === p ? 'on' : ''}`} onClick={() => setPalette(p)} />)}</div>
          <button className="ghost" onClick={() => setTheme(t => (t === 'dark' ? 'light' : 'dark'))} aria-label="Toggle theme">◐</button>
          <span><b>{user.name}</b><small>{ROLE_LABEL[user.role]}</small></span>
          <button onClick={logout}>Sign out</button>
        </div>
      </header>
      <main className="page">
        {page === 'overview' && <Overview onOpen={open} />}
        {page === 'detail' && panel && <PanelDetail key={panel.panel_id} panel={panel} onBack={() => { setPage('overview'); setPanel(null) }} onAsk={setPrefill} />}
        {page === 'photo' && panels.length > 0 && <PhotoCheck panels={panels} onAsk={setPrefill} />}
        {page === 'alerts' && <Alerts />}
        {page === 'history' && panels.length > 0 && <History user={user} panels={panels} />}
        {page === 'reports' && panels.length > 0 && <Reports panels={panels} />}
        {page === 'settings' && panels.length > 0 && <Settings user={user} panels={panels} />}
      </main>
      <ChatWidget panelId={ctxPanel?.panel_id} panelName={ctxPanel?.name} prefill={prefill} onPrefillUsed={() => setPrefill(null)} />
    </div>
    </ToastProvider>
  )
}
