import { useCallback, useEffect, useRef, useState } from 'react'
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Activity, ArrowRight, LayoutDashboard, Layers, MessageSquareText, Moon, Network, ShieldCheck, Sun, Upload } from 'lucide-react'
import { api, ApiError, session, type Instruments } from './api'
import { day, EvidenceProvider, Loaded, Names, useLoad } from './ui'
import Overview from './screens/Overview'
import Links from './screens/Links'
import { FundsScreen, RiskScreen } from './screens/RiskFunds'
import Ask from './screens/Ask'
import Trust from './screens/Trust'

const NAV = [
  ['/', 'Overview', LayoutDashboard], ['/links', 'Hidden links', Network], ['/risk', 'Risk', Activity],
  ['/funds', 'Funds', Layers], ['/ask', 'Ask', MessageSquareText], ['/trust', 'Trust', ShieldCheck],
] as const

export function Mark({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <path d="M8 9 24 16 8 23" fill="none" stroke="var(--s2)" strokeWidth="2.2" /><circle cx="8" cy="9" r="4" fill="var(--s1)" /><circle cx="8" cy="23" r="4" fill="var(--s1)" /><circle cx="24" cy="16" r="4.6" fill="var(--s2)" />
    </svg>
  )
}

function useTheme() {
  const [t, set] = useState<string>(() => { try { return localStorage.getItem('hl-theme') ?? '' } catch { return '' } })
  useEffect(() => {
    if (t) document.documentElement.dataset.theme = t
    else delete document.documentElement.dataset.theme
    try { if (t) localStorage.setItem('hl-theme', t) } catch { /* private window */ }
  }, [t])
  const dark = t ? t === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches
  return [dark, () => set(dark ? 'light' : 'dark')] as const
}

function ThemeButton() {
  const [dark, flip] = useTheme()
  return <button className="btn quiet small" onClick={flip} aria-label={dark ? 'Use light theme' : 'Use dark theme'}>{dark ? <Sun size={16} aria-hidden /> : <Moon size={16} aria-hidden />}</button>
}

function Start({ onReady }: { onReady: (id: string, name: string) => void }) {
  const q = useLoad(() => api.samples(), [])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const send = useCallback(async (blob: Blob, name: string) => {
    setBusy(true); setError('')
    try { onReady((await api.upload(blob, 'portfolio.csv')).portfolio_id, name) } catch (e) { setError(e instanceof ApiError ? e.message : 'The file could not be read.') } finally { setBusy(false) }
  }, [onReady])
  const take = (f?: File | null) => f && send(f, f.name.replace(/\.csv$/i, ''))
  useEffect(() => { document.title = 'HiddenLink' }, [])
  return (
    <main className="start">
      <div className="start-l">
        <div className="brand" style={{ padding: 0 }}><Mark /> HiddenLink</div>
        <div><h1>Different sectors. Same risk?</h1><p>HiddenLink opens your funds, reads what companies disclose, and shows the risks your holdings share, each with its source.</p></div>
        <p style={{ fontSize: 14, margin: 0 }}>Describes risk. Gives no advice. Portfolios stay in memory on this server and expire after six hours.</p>
      </div>
      <div className="start-r">
        <div style={{ display: 'grid', gap: 10 }}>
          <h2>Start with a sample portfolio</h2>
          <Loaded q={q} height={230}>{({ samples }) => <>{samples.map((s) => (
            <button key={s.id} className="pick" disabled={busy} onClick={() => send(new Blob([s.csv], { type: 'text/csv' }), s.name)}><b>{s.name}</b><span>{s.description}</span><ArrowRight size={18} aria-hidden /></button>
          ))}</>}</Loaded>
        </div>
        <div style={{ display: 'grid', gap: 10 }}>
          <h2>Or use your own</h2>
          <div className={`drop ${over ? 'over' : ''}`} onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files[0]) }}>
            <p className="muted">A CSV with the columns <code>id</code>, <code>kind</code> (stock, fund or cash) and <code>quantity</code>. Cost is optional.</p>
            <button className="btn" disabled={busy} onClick={() => file.current?.click()}><Upload size={16} aria-hidden /> Choose a CSV file</button>
            <input ref={file} type="file" accept=".csv,text/csv" hidden onChange={(e) => { take(e.target.files?.[0]); e.target.value = '' }} />
          </div>
          {error && <p role="alert" style={{ color: 'var(--crit)' }}>{error}</p>}
        </div>
      </div>
    </main>
  )
}

function Shell({ pid, name, onReset }: { pid: string; name: string; onReset: () => void }) {
  const loc = useLocation()
  const st = useLoad(() => api.status(), [])
  useEffect(() => { window.scrollTo(0, 0) }, [loc.pathname])
  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <div className="rail">
        <Link className="brand" to="/"><Mark /> HiddenLink</Link>
        <nav className="nav" aria-label="Main">{NAV.map(([to, label, I]) => <NavLink key={to} to={to} end={to === '/'}><I size={17} aria-hidden /> {label}</NavLink>)}</nav>
        <div className="rail-foot">
          <div><b style={{ color: 'var(--ink)' }}>{name}</b><br /><button className="btn quiet small" style={{ marginLeft: -8 }} onClick={onReset}>Change portfolio</button></div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><span>{st.data ? `Prices to ${day(st.data.prices_to)}` : ''}</span><ThemeButton /></div>
        </div>
      </div>
      <main className="main" id="main">
        <div className="mobile-top"><span className="brand" style={{ padding: 0 }}><Mark size={22} /> {name}</span><span><ThemeButton /><button className="btn quiet small" onClick={onReset}>Change</button></span></div>
        <Routes>
          <Route path="/" element={<Overview pid={pid} />} /><Route path="/links" element={<Links pid={pid} />} /><Route path="/risk" element={<RiskScreen pid={pid} />} />
          <Route path="/funds" element={<FundsScreen pid={pid} />} /><Route path="/ask" element={<Ask pid={pid} />} /><Route path="/trust" element={<Trust />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  )
}

export default function App() {
  const [pf, set] = useState<{ id: string; name: string } | null>(() => (session.portfolio ? { id: session.portfolio, name: session.name ?? 'Portfolio' } : null))
  const [ins, setIns] = useState<Instruments | null>(null)
  const reset = useCallback(() => { session.portfolio = null; session.name = null; set(null) }, [])
  useEffect(() => { api.instruments().then(setIns).catch(() => {}) }, [])
  // A portfolio from an earlier server run no longer exists: go back to the start instead of showing errors everywhere.
  const id = pf?.id
  useEffect(() => { if (id) api.summary(id).catch((e) => { if (e instanceof ApiError && e.status === 404) reset() }) }, [id, reset])
  return (
    <Names.Provider value={ins}>
      <EvidenceProvider>
        <BrowserRouter>
          {pf ? <Shell key={pf.id} pid={pf.id} name={pf.name} onReset={reset} /> : <Start onReady={(i, name) => { session.portfolio = i; session.name = name; set({ id: i, name }) }} />}
        </BrowserRouter>
      </EvidenceProvider>
    </Names.Provider>
  )
}
