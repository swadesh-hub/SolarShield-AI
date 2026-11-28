import React, { useEffect, useState } from 'react'
import Eco from './Eco.jsx'
import { Alerts, History, Reports } from './Pages.jsx'

function Tabs({ items, tab, setTab }) {
  return (
    <div className="tabs" role="tablist">
      {items.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>)}
    </div>
  )
}

/** Savings & reports: eco impact + the cleaning cost report in one place. */
export function Savings({ panels }) {
  const [tab, setTab] = useState('eco')
  return (
    <>
      <Tabs tab={tab} setTab={setTab} items={[['eco', '🌱 Money, water & CO₂ saved'], ['report', '📊 Cleaning cost report']]} />
      {tab === 'eco' ? <Eco panels={panels} /> : <Reports panels={panels} />}
    </>
  )
}

/** Alerts & cleaning log: what needs attention and what has been done. */
export function Care({ user, panels, initialTab = 'alerts', alerts = 0 }) {
  const [tab, setTab] = useState(initialTab)
  useEffect(() => setTab(initialTab), [initialTab])
  return (
    <>
      <Tabs tab={tab} setTab={setTab} items={[['alerts', `🔔 Alerts${alerts ? ` (${alerts})` : ''}`], ['log', '🛠 Cleaning log']]} />
      {tab === 'alerts' ? <Alerts /> : <History user={user} panels={panels} />}
    </>
  )
}
