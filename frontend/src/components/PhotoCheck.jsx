import React, { useEffect, useRef, useState } from 'react'
import { api, fmt } from '../api.js'
import Gauge, { CountUp } from './Gauge.jsx'
import { RiskBadge, Decision, Badge, Err } from './Common.jsx'
import { useToast } from './Toast.jsx'

/** Take / upload a photo of a panel -> colour-based soiling check -> blended cost-aware recommendation. */
export default function PhotoCheck({ panels, onAsk }) {
  const [pid, setPid] = useState(panels[0]?.panel_id)
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState(null)
  const [res, setRes] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [blend, setBlend] = useState(true)
  const [view, setView] = useState('heat')
  const [drag, setDrag] = useState(false)
  const toast = useToast()
  const camRef = useRef(null)
  const fileRef = useRef(null)

  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview])

  function pick(f) {
    if (!f) return
    if (!f.type.startsWith('image/')) { setErr('Please choose an image file (JPG, PNG or WebP).'); return }
    setErr(''); setRes(null); setFile(f); setPreview(URL.createObjectURL(f))
  }
  async function analyze() {
    setBusy(true); setErr(''); setRes(null)
    const f = new FormData()
    f.append('file', file); f.append('panel_id', pid); f.append('blend', blend)
    try { const r = await api('/vision/analyze', { method: 'POST', form: f }); setRes(r); setView('heat'); toast(r.warning ? 'No panel found in photo' : 'Photo analysed', r.warning ? 'err' : 'ok') }
    catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  const rec = res?.recommendation
  const v = res?.visual
  return (
    <>
      <h2>Photo check</h2>
      <p className="muted">Take or upload a photo of the solar panel glass. We score visible dust block by block, compare it with the performance-based estimate and re-run the clean-or-wait decision.</p>
      <Err e={err} />
      <section className="card">
        <div className="row gap wrap center">
          <label className="inline">Panel
            <select value={pid} onChange={e => { setPid(+e.target.value); setRes(null) }}>{panels.map(p => <option key={p.panel_id} value={p.panel_id}>{p.name}</option>)}</select></label>
          <label className="inline check"><input type="checkbox" checked={blend} onChange={e => setBlend(e.target.checked)} /> Combine with system estimate</label>
        </div>
        <div className={`drop ${drag ? 'over' : ''}`}
          onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
          onDrop={e => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files[0]) }}>
          {preview ? <img src={preview} alt="Your panel photo" /> : <div className="drop-hint"><span aria-hidden>📷</span><b>Drop a panel photo here</b><small>or use the buttons below</small></div>}
        </div>
        <div className="row gap wrap">
          <button onClick={() => camRef.current.click()}>📷 Take photo</button>
          <button onClick={() => fileRef.current.click()}>🖼 Upload image</button>
          <button className="primary" disabled={!file || busy} onClick={analyze}>{busy ? 'Analysing…' : '⚡ Analyse photo'}</button>
          {file && <button onClick={() => { setFile(null); setPreview(null); setRes(null) }}>Clear</button>}
          <input ref={camRef} type="file" accept="image/*" capture="environment" hidden onChange={e => pick(e.target.files[0])} />
          <input ref={fileRef} type="file" accept="image/*" hidden onChange={e => pick(e.target.files[0])} />
        </div>
        <p className="muted small">Tips: shoot straight at the glass in daylight, fill the frame with panels, avoid glare and shadows. The photo is analysed in memory and never stored.</p>
      </section>

      {res?.warning && <p className="warnline">⚠ {res.warning}</p>}
      {v?.panel_detected && (
        <>
          <section className="card hero r-none">
            <div className="row between wrap"><h3>Visual result (estimate)</h3>
              <div className="seg" role="group" aria-label="Image view"><button className={view === 'heat' ? 'on' : ''} onClick={() => setView('heat')}>Dust map</button><button className={view === 'orig' ? 'on' : ''} onClick={() => setView('orig')}>Original</button></div></div>
            <div className="photo-res">
              <img className="photo" src={view === 'heat' ? res.heatmap : preview} alt={view === 'heat' ? 'Dust heat map: green clean, red dusty' : 'Original photo'} />
              <div className="photo-stats">
                <Gauge value={v.visual_loss_pct} size={190} label="visual loss" />
                <div className="tiles one">
                  <div className="t-sun"><small>Dust coverage</small><b><CountUp value={v.dust_coverage_pct} suffix="%" /></b></div>
                  <div className="t-sky"><small>Photo confidence</small><b>{Math.round(v.confidence * 100)}%</b></div>
                </div>
                <div className="map-key" aria-hidden><i /> clean <u /> dusty</div>
              </div>
            </div>
            {res.ai_notes && <p className="ainotes">✦ <b>AI notes:</b> {res.ai_notes}</p>}
          </section>

          {rec && (
            <section className={`card hero r-${(rec.risk_class || 'none').toLowerCase()}`}>
              <h3>What the platform now recommends</h3>
              <div className="row gap wrap center"><Decision d={rec.decision} /><RiskBadge risk={rec.risk_class} />
                <Badge>Confidence {Math.round((rec.confidence || 0) * 100)}%</Badge>
                {rec.window_start && <strong>Window: {fmt.date(rec.window_start)} – {fmt.date(rec.window_end)}</strong>}</div>
              <p className="reason">{rec.reason}</p>
              <div className="tiles">
                <div><small>System estimate (today)</small><b>{fmt.pct(res.system?.current_loss_pct)}</b></div>
                <div><small>Photo estimate</small><b>{fmt.pct(v.visual_loss_pct)}</b></div>
                {res.blend && <div><small>Blended (photo weight {Math.round(res.blend.photo_weight * 100)}%)</small><b>{fmt.pct(res.blend.blended_loss_pct)}</b></div>}
                <div><small>Value vs cost</small><b>{fmt.rs(rec.value_rs)} <span className="muted">vs {fmt.rs(rec.cost_rs)}</span></b></div>
              </div>
              <div className="row gap wrap"><button onClick={() => onAsk(`I uploaded a photo of ${panels.find(p => p.panel_id === pid)?.name}. The photo suggests ${v.visual_loss_pct}% loss. Should I clean?`)}>✦ Ask AI about this</button></div>
            </section>
          )}
          <p className="muted small">🛈 {res.disclaimer}</p>
        </>
      )}
    </>
  )
}
