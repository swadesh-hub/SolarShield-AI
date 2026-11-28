import React, { useEffect, useRef, useState } from 'react'

const STEPS = [
  ['👋', 'Welcome to SolarShield AI', 'We watch your solar panels and tell you, in plain words, when cleaning is worth the money - and when to wait.'],
  ['🎯', 'Home gives you one answer', 'Every day the Home page says “Clean” or “No need to clean yet”, explains why, and shows what cleaning would cost and win back.'],
  ['📷', 'Check a photo', 'Take a picture of a panel. We look for dirt, bird droppings, cracks and hot spots and give a 0–100 health score.'],
  ['🌡', 'Why is power lost? · 🌧 Rain plan', 'Open a panel to see how much power is lost to heat (cannot be fixed) versus dirt (can be cleaned). If rain is coming within 72 hours, we hold off cleaning.'],
  ['🌱', 'Savings, alerts and your AI helper', 'See the money, water and CO₂ you save. Log each cleaning so advice stays accurate. Stuck? Tap ✦ Ask AI and ask in your own words.'],
]

/** First-visit guided tour (also available from the account menu). */
export default function Tour({ onClose }) {
  const [i, setI] = useState(0)
  const ref = useRef(null)
  useEffect(() => { ref.current?.focus() }, [i])
  useEffect(() => { const h = e => e.key === 'Escape' && onClose(); window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h) }, [onClose])
  const [ic, title, text] = STEPS[i]
  const last = i === STEPS.length - 1
  return (
    <div className="tour-bg" role="dialog" aria-modal="true" aria-label="Guided tour">
      <div className="tour card">
        <div className="tour-ic" aria-hidden>{ic}</div>
        <h2 ref={ref} tabIndex={-1}>{title}</h2>
        <p>{text}</p>
        <div className="dots" aria-hidden>{STEPS.map((_, k) => <i key={k} className={k === i ? 'on' : ''} />)}</div>
        <div className="row between">
          <button onClick={onClose}>Skip</button>
          <div className="row gap">{i > 0 && <button onClick={() => setI(i - 1)}>Back</button>}
            <button className="primary" onClick={() => (last ? onClose() : setI(i + 1))}>{last ? 'Start using it' : 'Next'}</button></div>
        </div>
      </div>
    </div>
  )
}
