import React, { useEffect, useState } from 'react'
import { api, session, setAuthLostHandler, ROLE_LABEL } from './api.js'
import Login from './components/Login.jsx'
import Home from './components/Home.jsx'
import PanelsList from './components/PanelsList.jsx'
import PanelDetail from './components/PanelDetail.jsx'
import Settings from './components/Settings.jsx'
import PhotoCheck from './components/PhotoCheck.jsx'
import { Savings, Care } from './components/Wrappers.jsx'
import ChatWidget from './components/ChatWidget.jsx'
import Tour from './components/Tour.jsx'
import Icon from './components/Icon.jsx'
import { ToastProvider } from './components/Toast.jsx'

// plain names + one sentence that says what each page is for
const NAV = [
  ['home', 'Home', 'grid', 'Your solar system today, in plain words'],
  ['panels', 'My panels', 'sun', 'Every panel and how it is doing'],
  ['photo', 'Photo check', 'camera', 'Take a photo to check for dirt, cracks and hot spots'],
  ['savings', 'Savings & reports', 'leaf', 'Money, water and CO₂ saved by cleaning only when it pays off'],
  ['care', 'Alerts & cleaning log', 'bell', 'Problems that need a look, and a record of every cleaning'],
]
const EXTRA = { settings: ['Settings', 'Costs and limits used for the cleaning advice'], detail: [null, 'Everything about this panel, one question at a time'] }
const PALETTES = ['brand', 'sunrise', 'ocean', 'forest', 'violet']

export default function App() {
  const [user, setUser] = useState(() => session.get()?.user || null)
  const [page, setPage] = useState('home')
  const [panel, setPanel] = useState(null)
  const [tab, setTab] = useState(undefined)       // initial tab for the panel page / care page
  const [panels, setPanels] = useState([])
  const [alerts, setAlerts] = useState(0)
  const [prefill, setPrefill] = useState(null)
  const [menu, setMenu] = useState(false)
  const [tour, setTour] = useState(false)
  const [theme, setTheme] = useState(() => { try { return localStorage.getItem('ss_theme') || '' } catch { return '' } })
  const [palette, setPalette] = useState(() => { try { return localStorage.getItem('ss_palette') || 'brand' } catch { return 'brand' } })

  useEffect(() => { document.documentElement.dataset.palette = palette; try { localStorage.setItem('ss_palette', palette) } catch { /* ignore */ } }, [palette])
  useEffect(() => { document.documentElement.dataset.theme = theme; try { localStorage.setItem('ss_theme', theme) } catch { /* ignore */ } }, [theme])
  useEffect(() => { setAuthLostHandler(() => setUser(null)) }, [])
  useEffect(() => { if (user) api('/panels').then(setPanels).catch(() => {}) }, [user])
  useEffect(() => { if (user) api('/alerts?status=active').then(a => setAlerts(a.length)).catch(() => {}) }, [user, page])
  useEffect(() => { if (user) { try { if (!localStorage.getItem('ss_tour_done')) setTour(true) } catch { /* ignore */ } } }, [user])

  if (!user) return <Login onLogin={u => { setUser(u); setPage('home'); setPanel(null) }} />
  const closeTour = () => { setTour(false); try { localStorage.setItem('ss_tour_done', '1') } catch { /* ignore */ } }
  const logout = () => { session.clear(); setUser(null); setMenu(false) }
  const go = (k, sub) => { setPage(k); setPanel(null); setTab(sub); setMenu(false); window.scrollTo?.(0, 0) }
  const open = (p, t) => { setPanel(p); setTab(t); setPage('detail'); window.scrollTo?.(0, 0) }
  const ctxPanel = panel || panels[0]
  const cur = NAV.find(n => n[0] === page)
  const title = page === 'detail' ? panel?.name : cur ? cur[1] : EXTRA[page]?.[0]
  const sub = cur ? cur[3] : EXTRA[page]?.[1]
  const cyclePalette = () => setPalette(p => PALETTES[(PALETTES.indexOf(p) + 1) % PALETTES.length])
  const dark = theme === 'dark' || (theme === '' && window.matchMedia?.('(prefers-color-scheme: dark)').matches)

  return (
    <ToastProvider>
      <div className="frame">
        <div className="shell3">
          <aside className="nav3" aria-label="Main navigation">
            <button className="logo3" onClick={() => go('home')} aria-label="SolarShield AI home"><img src="/logo.png" alt="SolarShield AI" /></button>
            <nav>
              {NAV.map(([k, l, ic]) => (
                <button key={k} className={page === k || (k === 'panels' && page === 'detail') ? 'on' : ''} onClick={() => go(k)} aria-current={page === k ? 'page' : undefined}>
                  <Icon name={ic} /><span>{l}</span>{k === 'care' && alerts > 0 && <em className="nb">{alerts}</em>}</button>))}
            </nav>
            <div className="nav3-bot">
              <button className={page === 'settings' ? 'on' : ''} onClick={() => go('settings')}><Icon name="sliders" /><span>Settings</span></button>
              <div className="tools3">
                <button onClick={cyclePalette} title={`Colour palette: ${palette}`} aria-label={`Change colour palette, now ${palette}`}><span className={`sw sw-${palette} on`} /></button>
                <button onClick={() => setTheme(dark ? 'light' : 'dark')} title="Dark / light" aria-label="Toggle dark mode"><Icon name="moon" size={18} /></button>
                <button onClick={() => setTour(true)} title="Take the tour" aria-label="Take the guided tour"><b>?</b></button>
              </div>
            </div>
          </aside>
          <div className="main3">
            <header className="top3">
              <div className="ttl">
                {page === 'detail' && <button className="round sm" onClick={() => go('panels')} aria-label="Back to my panels"><Icon name="back" size={16} /></button>}
                <div><h1>{title}</h1><p>{sub}</p></div>
              </div>
              <div className="top-actions">
                <button className="round" onClick={() => go('care', 'alerts')} aria-label={`Alerts (${alerts} active)`} title="Alerts"><Icon name="bell" size={18} />{alerts > 0 && <span className="dotbadge">{alerts}</span>}</button>
                <div className="avwrap">
                  <button className="avatar2" onClick={() => setMenu(m => !m)} aria-haspopup="menu" aria-expanded={menu} aria-label="Account menu">{user.name.slice(0, 1)}</button>
                  {menu && (
                    <div className="menu" role="menu">
                      <div className="menu-h"><b>{user.name}</b><small>{ROLE_LABEL[user.role]}</small></div>
                      <button role="menuitem" onClick={() => { setTour(true); setMenu(false) }}><span className="mi">🧭</span> Take the tour</button>
                      <button role="menuitem" onClick={() => go('settings')}><Icon name="sliders" size={16} /> Settings</button>
                      <button role="menuitem" onClick={logout}><Icon name="logout" size={16} /> Sign out</button>
                    </div>)}
                </div>
              </div>
            </header>
            <main className="content page">
              {page === 'home' && <Home onOpen={open} onGo={go} onAsk={setPrefill} onTour={() => setTour(true)} />}
              {page === 'panels' && <PanelsList onOpen={open} />}
              {page === 'detail' && panel && <PanelDetail key={`${panel.panel_id}-${tab}`} panel={panel} initialTab={tab} onBack={() => go('panels')} onAsk={setPrefill} />}
              {page === 'photo' && panels.length > 0 && <PhotoCheck panels={panels} onAsk={setPrefill} />}
              {page === 'savings' && panels.length > 0 && <Savings panels={panels} />}
              {page === 'care' && panels.length > 0 && <Care user={user} panels={panels} initialTab={tab || 'alerts'} alerts={alerts} />}
              {page === 'settings' && panels.length > 0 && <Settings user={user} panels={panels} />}
            </main>
          </div>
        </div>
        {tour && <Tour onClose={closeTour} />}
        <ChatWidget panelId={ctxPanel?.panel_id} panelName={ctxPanel?.name} prefill={prefill} onPrefillUsed={() => setPrefill(null)} />
      </div>
    </ToastProvider>
  )
}
