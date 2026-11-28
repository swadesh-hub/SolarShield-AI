import React, { useEffect, useMemo, useState } from 'react'
import { api, fmt } from '../api.js'
import Icon from './Icon.jsx'
import { AreaChart } from './Viz.jsx'
import { CountUp } from './Gauge.jsx'
import { Err } from './Common.jsx'

const STATUS = { Low: ['Good', 'ok'], Medium: ['Watch', 'warn'], High: ['Needs cleaning', 'bad'] }
const ACTION = {
  clean: ['Clean your panels', 'clean', '🧽', 'Cleaning is worth the cost right now.'],
  wait: ['No need to clean yet', 'wait', '✅', 'Washing now would cost more than the power it brings back.'],
  insufficient_data: ['Not enough data yet', 'none', '⏳', 'We need more recent readings before we can advise.'],
}
const clean = r => { const t = (r || '').replace(/^(Wait|Clean[^:]*): /, '').replace(/\s*\(break-even[^)]*\)/, ''); return t.charAt(0).toUpperCase() + t.slice(1) }

/** Home: one answer first, then the tools, then the evidence. */
export default function Home({ onOpen, onGo, onAsk, onTour }) {
  const [panels, setPanels] = useState(null)
  const [sel, setSel] = useState(null)
  const [series, setSeries] = useState(null)
  const [alerts, setAlerts] = useState(0)
  const [eco, setEco] = useState(null)
  const [info, setInfo] = useState(null)
  const [range, setRange] = useState('daily')
  const [err, setErr] = useState('')

  useEffect(() => {
    api('/panels').then(p => { setPanels(p); setSel(p[0]?.panel_id ?? null) }).catch(e => setErr(e.message))
    api('/alerts?status=active').then(a => setAlerts(a.length)).catch(() => {})
    api('/eco').then(setEco).catch(() => {})
    api('/data/info').then(setInfo).catch(() => {})
  }, [])
  const panel = panels?.find(p => p.panel_id === sel)
  useEffect(() => { if (panel) { setSeries(null); api(`/panels/${panel.panel_id}/series?days=365`).then(setSeries).catch(() => setSeries([])) } }, [sel]) // eslint-disable-line

  const chart = useMemo(() => {
    if (!series?.length) return null
    if (range === 'daily') { const s = series.slice(-30); return { labels: s.map(x => x.date.slice(5)), actual: s.map(x => x.measured_kwh), target: s.map(x => x.expected_kwh) } }
    const key = d => (range === 'weekly' ? (() => { const t = new Date(d); t.setDate(t.getDate() - ((t.getDay() + 6) % 7)); return t.toISOString().slice(5, 10) })() : d.slice(0, 7))
    const m = new Map()
    series.forEach(x => { if (x.measured_kwh == null || x.expected_kwh == null) return; const k = key(x.date); const v = m.get(k) || [0, 0]; v[0] += x.measured_kwh; v[1] += x.expected_kwh; m.set(k, v) })
    let ent = [...m.entries()]; ent = range === 'weekly' ? ent.slice(-26) : ent.slice(-12)
    return { labels: ent.map(([k]) => (range === 'monthly' ? new Date(k + '-01').toLocaleDateString('en-US', { month: 'short' }) : k)), actual: ent.map(([, v]) => v[0]), target: ent.map(([, v]) => v[1]) }
  }, [series, range])
  const last30 = useMemo(() => {
    if (!series?.length) return null
    const s = series.slice(-30).filter(x => x.measured_kwh != null && x.expected_kwh != null)
    const m = s.reduce((a, x) => a + x.measured_kwh, 0), e = s.reduce((a, x) => a + x.expected_kwh, 0)
    return e ? (m / e) * 100 : null
  }, [series])

  if (err) return <Err e={err} />
  if (!panels) return <p className="muted">Loading…</p>
  if (!panels.length) return <p className="muted">No panels are assigned to your account.</p>

  const working = panel.current_loss_pct != null ? 100 - panel.current_loss_pct : null
  const [aTitle, aTone, aIcon, aLine] = ACTION[panel.decision] || ACTION.insufficient_data
  const [stLabel, stTone] = STATUS[panel.risk_class] || ['No data', 'none']
  const TOOLS = [
    ['camera', 'blue', 'Check a panel photo', 'Take a picture to spot dirt, bird droppings, cracks and hot spots. Get a 0–100 health score.', () => onGo('photo')],
    ['sun', 'orange', 'Why is power being lost?', 'See how much is lost to heat (cannot be fixed) and to dirt (can be cleaned).', () => onOpen(panel, 'loss')],
    ['cloud', 'sky', 'Rain plan', 'We delay a wash when rain is forecast within 72 hours, so water and money are not wasted.', () => onOpen(panel, 'rain')],
    ['leaf', 'green', 'Savings', 'See the money, water and CO₂ you save by cleaning only when it pays off.', () => onGo('savings')],
    ['wrench', 'grey', 'Log a cleaning', 'Cleaned your panels? Record it so our advice stays accurate.', () => onGo('care', 'log')],
    ['search', 'violet', 'Ask the AI helper', 'Ask anything in your own words, like “Should I clean this week?”', () => onAsk('What should I know about my panels today?')],
  ]

  return (
    <div className="home">
      <section className={`card today ${aTone}`} aria-label="What should I do today">
        <div className="today-main">
          <div className="row between center"><small className="kicker">What should I do today?</small>
            {panels.length > 1 && <select className="pill-sel" value={sel} onChange={e => setSel(+e.target.value)} aria-label="Choose panel">{panels.map(p => <option key={p.panel_id} value={p.panel_id}>{p.name}</option>)}</select>}</div>
          <div className="todo-main"><span className="todo-ic" aria-hidden>{aIcon}</span><h2>{aTitle}</h2></div>
          <p className="todo-why">{clean(panel.reason) || aLine}</p>
          {panel.decision === 'clean' && panel.window_start && <p className="todo-when">📅 Best time: <b>{fmt.date(panel.window_start)}</b> to <b>{fmt.date(panel.window_end)}</b></p>}
          {panel.value_rs != null && (
            <div className="money"><div><small>Power you'd win back</small><b>{fmt.rs(panel.value_rs)}</b></div><div><small>Cost of cleaning</small><b>{fmt.rs(panel.cost_rs)}</b></div></div>)}
          <div className="row gap wrap"><button className="primary" onClick={() => onOpen(panel)}>See full details</button>
            <button onClick={() => onAsk(`Explain in simple words why I should ${panel.decision === 'clean' ? 'clean' : 'wait'}`)}>✦ Explain simply</button></div>
        </div>
        <div className="today-stats">
          <div className="stat">
            <small>Your panel is working at</small>
            <b className="stat-big">{working != null ? <CountUp value={working} decimals={1} suffix="%" /> : '—'}</b>
            <span className={`hbadge dark ${stTone}`}><i />{stLabel}</span>
            <em>100% means as good as perfectly clean. The rest is lost to dirt and heat.</em>
          </div>
          <button className="stat link" onClick={() => onGo('care', 'alerts')}>
            <small>Alerts</small><b className="stat-big"><CountUp value={alerts} decimals={0} /></b>
            <em>{alerts ? 'Things that need a look. Tap to see them.' : 'All clear - nothing needs your attention.'}</em></button>
          <button className="stat link" onClick={() => onGo('savings')}>
            <small>Saved in the last year</small><b className="stat-big">{eco ? <CountUp value={eco.money.total_rs} decimals={0} prefix="₹ " /> : '—'}</b>
            <em>{eco ? `${eco.water.total_l.toLocaleString('en-IN')} litres of water · ${eco.carbon.co2_saved_kg.toLocaleString('en-IN')} kg CO₂ avoided` : ''}</em></button>
        </div>
      </section>

      <h3 className="sec">What would you like to do?</h3>
      <div className="tools">
        {TOOLS.map(([ic, tone, t, d, fn]) => (
          <button key={t} className="tool" onClick={fn}>
            <span className={`tbubble ${tone}`}><Icon name={ic} size={22} /></span>
            <b>{t}</b><span>{d}</span><em>Open <Icon name="arrow" size={14} /></em></button>))}
      </div>

      <div className="grid two">
        <section className="card ecard" aria-label="Energy production">
          <div className="row between center"><div><h3>Power your panels made</h3><small className="sub">Compared with clean panels</small></div>
            <div className="mini-seg" role="group" aria-label="Range">{[['daily', 'Days'], ['weekly', 'Weeks'], ['monthly', 'Months']].map(([r, l]) => <button key={r} className={range === r ? 'on' : ''} onClick={() => setRange(r)}>{l}</button>)}</div></div>
          {chart ? <AreaChart labels={chart.labels} actual={chart.actual} target={chart.target} unit=" kWh" /> : <p className="muted">Loading…</p>}
          <div className="legend"><span><i style={{ background: 'linear-gradient(90deg,#7bc043,#f26a21)' }} />what your panels made</span><span><i className="dots" />what clean panels would make</span></div>
        </section>
        <section className="card tcard" aria-label="Production versus clean panels">
          <div className="row between center"><div><h3>How close to clean-panel output?</h3><small className="sub">Last 30 days</small></div><div className="big-pct"><CountUp value={last30 ?? 0} decimals={0} suffix="%" /></div></div>
          <div className="tbar" aria-label={`Your panels make ${Math.round(last30 || 0)}% of what clean panels would`}><i style={{ width: Math.min(100, last30 ?? 0) + '%' }} /><u style={{ left: Math.min(100, last30 ?? 0) + '%' }} /></div>
          <p className="muted">{last30 == null ? '' : last30 >= 97 ? 'Excellent - dust is barely affecting your output.' : last30 >= 90 ? 'Good - a little power is being lost to dust and heat.' : 'Noticeable losses - check the cleaning advice above.'}</p>
          <button onClick={onTour}>🧭 Take the 1-minute tour</button>
        </section>
      </div>

      <section className="card">
        <div className="row between center"><h3>Your panels</h3><button onClick={() => onGo('panels')}>See all <Icon name="arrow" size={14} /></button></div>
        <div className="table-wrap"><table>
          <thead><tr><th>Panel</th><th title="Share of power lost because of dust and dirt (estimate)">Power lost to dirt</th><th title="How much power the panel delivers compared with a clean one">Working at</th><th>Status</th><th>Advice</th></tr></thead>
          <tbody>{panels.map(p => {
            const [lab, tone] = STATUS[p.risk_class] || ['No data', 'none']
            return (
              <tr key={p.panel_id} className="click" onClick={() => onOpen(p)} tabIndex={0} onKeyDown={e => e.key === 'Enter' && onOpen(p)}>
                <td><b>{p.name}</b></td><td>{fmt.pct(p.current_loss_pct)}</td><td>{p.current_loss_pct != null ? fmt.pct(100 - p.current_loss_pct) : '—'}</td>
                <td><span className={`hbadge dark ${tone}`}><i />{lab}</span></td><td>{(ACTION[p.decision] || ACTION.insufficient_data)[0]}</td></tr>)
          })}</tbody></table></div>
        <p className="muted small">All loss figures are estimates worked out from your power readings and the weather, not direct dust measurements.</p>
        {info && <p className="muted small datanote">📊 <b>Data:</b> {info.site_notes?.[panel.site_id] || `${info.note} ${info.output}`}</p>}
      </section>
    </div>
  )
}
