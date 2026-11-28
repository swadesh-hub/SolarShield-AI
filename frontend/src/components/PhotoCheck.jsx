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
  const [view, setView] = useState('defects')
  const [kind, setKind] = useState('visual')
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
    f.append('file', file); f.append('panel_id', pid); f.append('blend', blend); f.append('full', true); f.append('kind', kind)
    try { const r = await api('/vision/analyze', { method: 'POST', form: f }); setRes(r); setView('defects'); toast(r.warning && !r.health ? 'No panel found in photo' : 'Photo analysed', r.warning && !r.health ? 'err' : 'ok') }
    catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  const rec = res?.recommendation
  const v = res?.visual
  const hc = res?.health
  return (
    <>
      <h2 className="sr-only">Photo check</h2>
      <p className="muted">Take or upload a photo of the solar panel glass. We score visible dust block by block, compare it with the performance-based estimate and re-run the clean-or-wait decision.</p>
      <Err e={err} />
      <section className="card">
        <div className="row gap wrap center">
          <label className="inline">Panel
            <select value={pid} onChange={e => { setPid(+e.target.value); setRes(null) }}>{panels.map(p => <option key={p.panel_id} value={p.panel_id}>{p.name}</option>)}</select></label>
          <label className="inline">Photo type
            <select value={kind} onChange={e => { setKind(e.target.value); setRes(null) }}><option value="visual">Normal photo</option><option value="thermal">Thermal (IR) photo</option></select></label>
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
      {hc && <HealthCard hc={hc} src={{ defects: hc.annotated, heat: res.heatmap, orig: preview }} view={view} setView={setView} showHeat={v?.panel_detected} />}
      {v?.panel_detected && (
        <>
          <section className="card hero r-none">
            <div className="row between wrap"><h3>Dust & performance impact (estimate)</h3></div>
            <div className="photo-res">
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

const LABEL = { dust: 'Dust / soiling', bird_droppings: 'Bird droppings', crack: 'Glass / cell crack', hotspot: 'Hotspot', physical_damage: 'Physical damage', electrical_damage: 'Electrical damage', snow: 'Snow cover' }
const ICON = { dust: '🌫', bird_droppings: '🐦', crack: '⚡', hotspot: '🔥', physical_damage: '💥', electrical_damage: '🔥', snow: '❄️' }

function HealthCard({ hc, src, view, setView, showHeat }) {
  const tone = hc.score >= 85 ? 'low' : hc.score >= 70 ? 'low' : hc.score >= 50 ? 'medium' : 'high'
  const R = 52, C = 2 * Math.PI * R
  const views = [['defects', 'Defects'], ...(showHeat ? [['heat', 'Dust map']] : []), ['orig', 'Original']]
  return (
    <section className={`card hero r-${tone}`} aria-label="Panel health">
      <div className="row between wrap center"><h3>Panel health check</h3>
        <div className="row gap center"><Badge tone={hc.engine === 'heuristic' ? 'warn' : 'ok'}>Engine: {{ yolo11: 'YOLOv11 detector', 'yolo11-cls': 'YOLOv11 classifier (trained)', heuristic: 'basic colour check (no trained model)' }[hc.engine]}</Badge>
          <div className="seg" role="group" aria-label="Image view">{views.map(([k, l]) => <button key={k} className={view === k ? 'on' : ''} onClick={() => setView(k)}>{l}</button>)}</div></div></div>
      <div className="photo-res">
        <img className="photo" src={src[view] || src.orig} alt="Analysed panel photo" />
        <div className="photo-stats">
          <div className="ring" role="img" aria-label={`Health score ${hc.score} out of 100, ${hc.grade}`}>
            <svg viewBox="0 0 120 120" width="170"><circle cx="60" cy="60" r={R} className="ring-bg" />
              <circle cx="60" cy="60" r={R} className={`ring-fg ${tone}`} strokeDasharray={C} strokeDashoffset={C * (1 - hc.score / 100)} transform="rotate(-90 60 60)" /></svg>
            <div className="ring-txt"><b><CountUp value={hc.score} decimals={0} /></b><small>/100</small></div>
          </div>
          <strong className={`grade ${tone}`}>{hc.grade}</strong>
          <div className="pen">{Object.entries(hc.penalties).filter(([, v]) => v > 0).map(([k, v]) => <span key={k}>{ICON[k]} −{v}</span>)}</div>
        </div>
      </div>
      {hc.classifier && <div className="cls"><small className="muted">What the AI sees in this photo</small>{Object.entries(hc.classifier.probs).slice(0, 4).map(([k, v]) => <div key={k} className="cls-row"><span>{k.replace('-', ' ')}</span><div className="cmp-track"><i style={{ width: v * 100 + '%', background: k === 'clean' ? 'var(--c-ok)' : 'var(--c-heat)' }} /></div><b>{Math.round(v * 100)}%</b></div>)}</div>}
      {hc.defects.length === 0 ? <p className="okline">✔ No defects detected in this photo.</p> : (
        <ul className="defects">{hc.defects.map((d, i) => (
          <li key={i} className={`sev-${d.severity}`}><span className="dicon" aria-hidden>{ICON[d.type]}</span>
            <div><b>{LABEL[d.type]}</b> <Badge tone={d.severity === 'high' ? 'bad' : d.severity === 'medium' ? 'warn' : ''}>{d.severity} severity</Badge> <small className="muted">· {d.area_pct != null ? `${d.area_pct}% of image · ` : ''}confidence {Math.round(d.confidence * 100)}%</small>
              <div className="muted small">{d.action}</div></div></li>))}</ul>)}
      {hc.notes.map((n, i) => <p key={i} className="muted small">ⓘ {n}</p>)}
      <p className="muted small">🛈 {hc.disclaimer}</p>
    </section>
  )
}
