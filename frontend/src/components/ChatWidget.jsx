import React, { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'

const START = [
  'Should I clean the panels now?', 'Why is the risk what it is?', 'What is the break-even cost?',
  'Is rain coming?', 'How accurate is the model?', 'How do I record a cleaning?',
]

/** Floating SolarShield AI assistant. Answers from the selected panel's live data (LLM if configured, rules otherwise). */
export default function ChatWidget({ panelId, panelName, prefill, onPrefillUsed }) {
  const [open, setOpen] = useState(false)
  const [msgs, setMsgs] = useState([{ role: 'assistant', content: 'Hi, I\'m the SolarShield AI assistant. Ask me whether to clean or wait, what the risk means, or how the numbers were worked out.' }])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [mode, setMode] = useState(null)
  const end = useRef(null)

  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs, open])
  useEffect(() => { if (prefill) { setOpen(true); send(prefill); onPrefillUsed?.() } }, [prefill]) // eslint-disable-line

  async function send(q) {
    q = (q ?? text).trim()
    if (!q || busy) return
    setText('')
    const history = msgs.filter(m => m.role !== 'error').slice(1)
    setMsgs(m => [...m, { role: 'user', content: q }])
    setBusy(true)
    try {
      const r = await api('/chat', { method: 'POST', body: { message: q, panel_id: panelId ?? null, history } })
      setMode(r.mode)
      setMsgs(m => [...m, { role: 'assistant', content: r.answer }])
    } catch (e) {
      setMsgs(m => [...m, { role: 'error', content: e.message }])
    } finally { setBusy(false) }
  }

  return (
    <>
      <button className="chat-fab" onClick={() => setOpen(o => !o)} aria-label="Open AI assistant" aria-expanded={open}>
        {open ? '✕' : '✦ Ask AI'}
      </button>
      {open && (
        <section className="chat" aria-label="SolarShield AI assistant">
          <header>
            <div><strong>SolarShield AI</strong><small>{panelName ? `Context: ${panelName}` : 'No panel selected'}</small></div>
            {mode && <span className="badge">{mode === 'llm' ? 'Claude model' : 'Built-in rules'}</span>}
          </header>
          <div className="chat-body" role="log" aria-live="polite">
            {msgs.map((m, i) => <div key={i} className={`bubble ${m.role}`}>{m.content}</div>)}
            {busy && <div className="bubble assistant typing">Thinking…</div>}
            <div ref={end} />
          </div>
          <div className="chips">
            {START.map(s => <button key={s} onClick={() => send(s)} disabled={busy}>{s}</button>)}
          </div>
          <form onSubmit={e => { e.preventDefault(); send() }}>
            <input value={text} onChange={e => setText(e.target.value)} placeholder="Ask about this panel…" maxLength={1000} aria-label="Message" />
            <button type="submit" disabled={busy || !text.trim()}>Send</button>
          </form>
          <p className="chat-note">Advisory only. Soiling figures are estimates, not dust measurements.</p>
        </section>
      )}
    </>
  )
}
