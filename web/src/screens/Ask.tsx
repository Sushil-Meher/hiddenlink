import { useEffect, useRef, useState } from 'react'
import { ArrowUp, ShieldCheck, ShieldQuestion } from 'lucide-react'
import { api, ApiError, type Answer } from '../api'
import { Head, Loaded, Note, useEvidence, useLoad } from '../ui'

const IDEAS = ['Which of my holdings share crude oil risk?', 'What was my worst fall, and how does it compare with the Nifty 500?', 'Which holding adds the most risk?', 'What would a COVID-like crash have done?', 'What does InterGlobe Aviation say about foreign currency risk?']
const TOOL: Record<string, string> = {
  get_portfolio: 'Read holdings and health score', get_risk_metrics: 'Calculated risk', get_benchmark_comparison: 'Compared with an index', get_fund_overlap: 'Measured fund overlap',
  get_shared_exposures: 'Looked up shared exposures', trace_exposure_path: 'Traced a link in the exposure graph', search_filings: 'Searched annual reports', run_stress_test: 'Replayed a past fall',
}
type Turn = { q: string; a?: Answer; error?: ApiError }

export default function Ask({ pid }: { pid: string }) {
  const [turns, set] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const st = useLoad(() => api.status(), [])
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { if (turns.length) end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' }) }, [turns])
  const ask = async (q: string) => {
    q = q.trim()
    if (!q || busy) return
    setBusy(true); setText('')
    set((t) => [...t, { q }])
    let r: Partial<Turn>
    try { r = { a: await api.ask(pid, q) } } catch (e) { r = { error: e instanceof ApiError ? e : new ApiError(0, 'error', 'Something went wrong.') } }
    set((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, ...r } : x)))
    setBusy(false)
  }
  return (
    <div className="wrap">
      <Head title="Ask">Answers use only calculated figures and the reports that have been read. Every sentence is checked by code before it is shown.</Head>
      <Loaded q={st} height={40}>{(s) => s.llm_enabled ? <></> : <Note>AI answers are switched off. The rest of the app still works; the switch is on the Trust page.</Note>}</Loaded>
      <div className="ask">
        {turns.length === 0 && <div><h2 style={{ marginBottom: 10 }}>Try one of these</h2><div className="chips">{IDEAS.map((i) => <button key={i} className="chip" disabled={busy} onClick={() => ask(i)}>{i}</button>)}</div></div>}
        <div className="grid" style={{ gap: 26 }} aria-live="polite">
          {turns.map((t, i) => (
            <div className="turn" key={i}>
              <p className="q">{t.q}</p>
              {t.a ? <Reply a={t.a} /> : t.error ? <div className="a" role="alert"><p>{t.error.message}</p></div> : <div className="a"><p className="muted">Choosing tools and checking figures…</p></div>}
            </div>
          ))}
        </div>
        <form className="composer" onSubmit={(e) => { e.preventDefault(); ask(text) }}>
          <label className="sr" htmlFor="q">Your question</label>
          <input id="q" className="field" value={text} maxLength={500} autoComplete="off" placeholder="Ask about this portfolio" onChange={(e) => setText(e.target.value)} />
          <button className="btn primary" disabled={busy || !text.trim()} aria-label="Ask"><ArrowUp size={18} aria-hidden /></button>
        </form>
        <div ref={end} />
      </div>
    </div>
  )
}

function Reply({ a }: { a: Answer }) {
  const show = useEvidence()
  const [open, setOpen] = useState<string | null>(null)
  const fact = a.facts.find((f) => f.id === open)
  const n = new Map(a.facts.map((f, i) => [f.id, i + 1]))
  const ok = a.status === 'answered'
  return (
    <div className="a">
      {a.lead && <p>{a.lead}</p>}
      {a.sentences.length > 0 && (
        <ul>{a.sentences.map((s, i) => <li key={i}>{s.text.replace(/\.?$/, '.')}{s.facts.map((f) => <button key={f} className="cite" aria-expanded={open === f} aria-label={`Source ${n.get(f)}`} onClick={() => setOpen(open === f ? null : f)}>{n.get(f)}</button>)} </li>)}</ul>
      )}
      {fact && (
        <div className="clip" style={{ borderLeftColor: 'var(--s1)' }}>
          <p style={{ overflowWrap: 'anywhere' }}>{fact.text}</p>
          <footer><span>Source {n.get(fact.id)}</span>{fact.evidence.length > 0 && <button className="btn quiet small" onClick={() => show(fact.evidence, 'Evidence')}>Open the filing evidence</button>}</footer>
        </div>
      )}
      <details className="how">
        <summary><span style={{ display: 'inline-flex', gap: 7, alignItems: 'center', verticalAlign: 'middle' }}>{ok ? <ShieldCheck size={15} aria-hidden /> : <ShieldQuestion size={15} aria-hidden />}
          {ok ? (a.verifier.removed ? `Checked; ${a.verifier.removed} unsupported sentence${a.verifier.removed > 1 ? 's' : ''} removed` : 'Every sentence checked') : a.status === 'advice_declined' ? 'Advice question, answered with facts only' : 'Declined: not enough evidence'}</span></summary>
        <ul>
          {a.tools.map((t, i) => <li key={i}>{TOOL[t.tool] ?? t.tool}{t.args && Object.values(t.args).filter(Boolean).length > 0 && `: ${Object.values(t.args).filter(Boolean).join(', ')}`}</li>)}
          {a.verifier.problems.map((p) => <li key={p}>Verifier: {p}</li>)}
          <li>{a.model === 'rule' ? 'Answered by a fixed rule, with no AI model' : `Model: ${a.model.split(':').slice(1).join(':')}${a.model.startsWith('ollama') ? ' on this computer' : ' through Groq'}`}, {a.seconds.toFixed(1)} s</li>
          {a.notes.map((x) => <li key={x}>{x}</li>)}
        </ul>
      </details>
    </div>
  )
}
