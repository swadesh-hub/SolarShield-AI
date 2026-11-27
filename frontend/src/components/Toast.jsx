import React, { createContext, useCallback, useContext, useState } from 'react'

const Ctx = createContext(() => {})
export const useToast = () => useContext(Ctx)

export function ToastProvider({ children }) {
  const [items, setItems] = useState([])
  const push = useCallback((text, tone = 'ok') => {
    const id = Math.random()
    setItems(i => [...i, { id, text, tone }])
    setTimeout(() => setItems(i => i.filter(t => t.id !== id)), 3500)
  }, [])
  return (
    <Ctx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map(t => <div key={t.id} className={`toast ${t.tone}`}>{t.tone === 'ok' ? '✔' : '⚠'} {t.text}</div>)}
      </div>
    </Ctx.Provider>
  )
}
