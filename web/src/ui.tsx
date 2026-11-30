import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { AlertTriangle, CircleAlert, Info, RefreshCw, X } from 'lucide-react'
import { api, ApiError, type Evidence, type Instruments } from './api'

export const pct = (x: number, d = 1) => `${(100 * x).toFixed(d)}%`
export const signed = (x: number, d = 1) => `${x > 0 ? '+' : x < 0 ? '−' : ''}${Math.abs(100 * x).toFixed(d)}%`
export const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
export const GRADES: Record<string, string> = { A: 'Disclosed figure', B: 'Cost line in accounts', C: 'Stated in words, no size' }

/* data loading with one set of states everywhere */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [s, set] = useState<{ data?: T; error?: ApiError; loading: boolean }>({ loading: true })
  const [n, bump] = useState(0)
  useEffect(() => {
    let live = true
    set((x) => ({ ...x, loading: true, error: undefined }))
    fn().then((data) => live && set({ data, loading: false })).catch((e) => live && set({ error: e instanceof ApiError ? e : new ApiError(0, 'error', String(e?.message ?? e)), loading: false }))
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, n])
  return { ...s, retry: useCallback(() => bump((v) => v + 1), []) }
}

export function Loaded<T>({ q, children, height = 160 }: { q: { data?: T; error?: ApiError; loading: boolean; retry: () => void }; children: (d: T) => ReactNode; height?: number }) {
  if (q.error) return <Failed error={q.error} retry={q.retry} />
  if (q.data === undefined) return <div className="skel" style={{ minHeight: height }} role="status"><span className="sr">Loading</span></div>
  return <>{children(q.data)}</>
}

export function Failed({ error, retry }: { error: ApiError; retry: () => void }) {
  return (
    <div className="state" role="alert">
      <CircleAlert size={24} aria-hidden />
      <p>{error.message}</p>
      <button className="btn" onClick={retry}><RefreshCw size={15} aria-hidden /> Try again</button>
    </div>
  )
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return <div className="state"><h2>{title}</h2><p style={{ maxWidth: '52ch' }}>{children}</p></div>
}

export function Card({ title, sub, action, children, className = '' }: { title?: string; sub?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {title && <header><div><h2>{title}</h2>{sub && <p>{sub}</p>}</div>{action}</header>}
      {children}
    </section>
  )
}

export function Note({ children }: { children: ReactNode }) {
  return <div className="note"><Info size={16} aria-hidden /><div>{children}</div></div>
}

export function Severity({ level }: { level: 'high' | 'medium' | 'info' }) {
  const I = level === 'high' ? CircleAlert : level === 'medium' ? AlertTriangle : Info
  return <span className={`sev-${level}`} title={level}><I size={18} aria-hidden style={{ marginTop: 2 }} /><span className="sr">{level === 'info' ? 'Note' : `${level} importance`}</span></span>
}

export function Head({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  useEffect(() => { document.title = `${title} · HiddenLink` }, [title])
  return <div className="head"><div><h1>{title}</h1>{children && <p>{children}</p>}</div>{action}</div>
}

/* names for symbols */
export const Names = createContext<Instruments | null>(null)
export function useNames() {
  const i = useContext(Names)
  return useCallback((s: string) => s === 'CASH' ? 'Cash, debt and hedged positions' : i?.stocks.find((x) => x.symbol === s)?.name ?? i?.funds.find((x) => x.code === s)?.name ?? i?.others?.[s] ?? s, [i])
}

/* evidence drawer */
const Drawer = createContext<(ids: string[], title: string) => void>(() => {})
export const useEvidence = () => useContext(Drawer)

export function EvidenceProvider({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [st, set] = useState<{ ids: string[]; title: string }>({ ids: [], title: '' })
  const open = useCallback((ids: string[], title: string) => { set({ ids, title }); ref.current?.showModal() }, [])
  return (
    <Drawer.Provider value={open}>
      {children}
      <dialog ref={ref} className="drawer" aria-label="Evidence" onClick={(e) => e.target === ref.current && ref.current?.close()}>
        <div className="drawer-in">
          <div className="head"><h2>{st.title}</h2><button className="btn quiet" onClick={() => ref.current?.close()} aria-label="Close"><X size={18} aria-hidden /></button></div>
          {st.ids.map((id) => <EvidenceById key={id} id={id} />)}
        </div>
      </dialog>
    </Drawer.Provider>
  )
}

function EvidenceById({ id }: { id: string }) {
  const q = useLoad(() => api.evidence(id), [id])
  const name = useNames()
  // Search passages are cited by id but are not stored as reviewed evidence; the answer itself shows their text.
  if (q.error?.status === 404) return null
  return <Loaded q={q} height={96}>{(e) => <Clip e={e} name={name(e.symbol)} />}</Loaded>
}

export function Clip({ e, name }: { e: Evidence; name: string }) {
  const [grade, how] = e.method.split(':')
  const by = { table: 'Read by code from a table', row: 'Read by code from a table row', cost_line: 'Read by code from the accounts', model: 'Found by the local AI model, checked by code' }[how] ?? how
  return (
    <figure className="clip">
      <blockquote>{e.quote}</blockquote>
      <footer>
        <strong style={{ color: 'var(--ink)' }}>{name}</strong><span>Page {e.page} of the PDF, {e.document.replace(/^\S+ /, '')}</span>
        <span className="tag">{grade}: {GRADES[grade] ?? grade}</span>
        <span>{by}.</span><span>{e.reviewed_by ? `Checked by ${e.reviewed_by}.` : 'Not yet checked by a person.'}</span>
      </footer>
    </figure>
  )
}
