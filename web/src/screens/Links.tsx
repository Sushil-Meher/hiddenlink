import { useMemo, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { api, type GEdge, type GNode } from '../api'
import { useWidth } from '../charts'
import { Card, Clip, Empty, Head, Loaded, Note, pct, useLoad, useNames } from '../ui'

type H = Extract<GNode, { kind: 'holding' }>
type F = Extract<GNode, { kind: 'factor' }>

export default function Links({ pid }: { pid: string }) {
  const q = useLoad(() => api.graph(pid), [pid])
  const [sel, setSel] = useState<string | null>(null)
  return (
    <div className="wrap">
      <Head title="Hidden links">Risks that run through several holdings at once, traced to what each company disclosed. A high score means one risk crosses sectors, so a sector chart would not show it.</Head>
      <Loaded q={q} height={420}>{(g) => {
        const factors = g.nodes.filter((n): n is F => n.kind === 'factor')
        const holdings = g.nodes.filter((n): n is H => n.kind === 'holding')
        const ranked = factors.filter((f) => f.holdings >= 2).sort((a, b) => b.score - a.score || b.hidden - a.hidden || (b.breadth ?? 0) - (a.breadth ?? 0))
        if (!factors.length) return <Card><Empty title="No exposures found yet">{g.coverage === 0 ? 'None of these companies’ annual reports has been read. That means their risks are unknown, not that they are safe.' : 'The reports that were read do not disclose a material shared exposure.'}</Empty></Card>
        const cur = sel ?? ranked[0]?.id ?? factors[0].id
        return <>
          {g.coverage < 0.999 && <Note>Reports have been read for <b>{pct(g.coverage, 0)}</b> of this portfolio. {g.unread.length > 0 && <>Not read: {g.unread.join(', ')}. </>}Anything not read is unknown, not safe.</Note>}
          <Card title="How risk flows through the portfolio" sub="Line width is the holding’s weight. Select any box to see its evidence.">
            <Flow holdings={holdings} factors={factors} edges={g.edges} sel={cur} onSel={setSel} />
          </Card>
          <div className="grid two">
            <Detail id={cur} holdings={holdings} factors={factors} edges={g.edges} />
            <Card title="All shared risks" sub="Shared by two or more holdings">
              {ranked.length === 0 ? <p className="muted">No risk is shared by two holdings whose reports have been read.</p> : <>
                <div className="linkrow small faint" style={{ border: 0, cursor: 'default', padding: '0 10px 6px' }}><span>Risk</span><span className="r">Weight</span><span className="r">Score</span></div>
                {ranked.map((f) => (
                  <button key={f.id} className="linkrow" aria-pressed={cur === f.id} onClick={() => setSel(f.id)}>
                    <b>{f.label}</b><span className="r">{pct(f.breadth ?? 0, 0)}</span><span className="r"><b>{f.score.toFixed(2)}</b></span>
                    <span className="who">{f.holdings} holdings{!f.disclosed && ', linked by our own rule'}{f.common !== null && `; ${pct(f.common, 0)} of companies report it`}</span>
                  </button>
                ))}
              </>}
              <p className="small faint" style={{ marginTop: 14 }}>Score = weight × (1 − largest sector’s share of it) × (1 − share of the companies read that report this risk). It is zero when all the weight is in one sector, and near zero for a risk nearly every company reports, such as interest rates.</p>
            </Card>
          </div>
        </>
      }}</Loaded>
    </div>
  )
}

function Flow({ holdings, factors, edges, sel, onSel }: { holdings: H[]; factors: F[]; edges: GEdge[]; sel: string; onSel: (s: string) => void }) {
  const [ref, w0] = useWidth<HTMLDivElement>()
  const w = Math.max(720, w0)
  const L = useMemo(() => {
    const hs = holdings.filter((h) => edges.some((e) => e.source === h.id)).sort((a, b) => a.sector.localeCompare(b.sector) || b.weight - a.weight)
    const parents = factors.filter((f) => edges.some((e) => e.derived && e.target === f.id))
    const direct = factors.filter((f) => !parents.includes(f))
    const hy = new Map(hs.map((h, i) => [h.id, i]))
    const mean = (id: string) => { const v = edges.filter((e) => e.target === id && hy.has(e.source)).map((e) => hy.get(e.source)!); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : 99 }
    direct.sort((a, b) => mean(a.id) - mean(b.id))
    const dy = new Map(direct.map((d, i) => [d.id, i]))
    const pm = (id: string) => { const v = edges.filter((e) => e.target === id && e.derived).map((e) => dy.get(e.source) ?? 0); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : 0 }
    parents.sort((a, b) => pm(a.id) - pm(b.id))
    return { hs, direct, parents }
  }, [holdings, factors, edges])
  const row = 46, top = 34
  const rows = Math.max(L.hs.length, L.direct.length, L.parents.length)
  const height = top + rows * row + 6
  const bw = { h: Math.min(210, w * 0.27), f: Math.min(200, w * 0.25) }
  const X = { h: 0, d: L.parents.length ? (w - bw.f) / 2 : w - bw.f, p: w - bw.f }
  const pos = new Map<string, { x: number; y: number; w: number }>()
  const place = (list: { id: string }[], x: number, bw2: number) => { const gap = (rows * row) / Math.max(list.length, 1); list.forEach((n, i) => pos.set(n.id, { x, y: top + gap * (i + 0.5), w: bw2 })) }
  place(L.hs, X.h, bw.h); place(L.direct, X.d, bw.f); place(L.parents, X.p, bw.f)

  const lit = useMemo(() => {
    const on = new Set([sel])
    const grow = (dir: 'source' | 'target') => { let n = -1; while (n !== on.size) { n = on.size; edges.forEach((e) => { if (on.has(e[dir === 'source' ? 'target' : 'source'])) on.add(e[dir]) }) } }
    const isHolding = holdings.some((h) => h.id === sel)
    if (isHolding) grow('target'); else grow('source')
    return on
  }, [sel, edges, holdings])
  const maxW = Math.max(...L.hs.map((h) => h.weight), 0.01)
  const weight = new Map(holdings.map((h) => [h.id, h.weight]))
  const curve = (a: { x: number; y: number; w: number }, b: { x: number; y: number }) => { const x0 = a.x + a.w, m = (x0 + b.x) / 2; return `M${x0},${a.y}C${m},${a.y} ${m},${b.y} ${b.x},${b.y}` }
  const key = (id: string) => (e: React.KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSel(id) } }
  const clip = (s: string, px: number) => { const n = Math.floor(px / 7.1); return s.length > n ? `${s.slice(0, n - 1)}…` : s }

  return (
    <div>
      <div className="legend">
        <span><i className="box" style={{ background: 'var(--s1)' }} />Holding</span><span><i className="box" style={{ background: 'var(--s2)' }} />Risk</span>
        <span><svg width="26" height="6" aria-hidden><path d="M0 3H26" stroke="var(--ink-3)" strokeWidth="2" /></svg>Disclosed by the company</span>
        <span><svg width="26" height="6" aria-hidden><path d="M0 3H26" stroke="var(--ink-3)" strokeWidth="2" strokeDasharray="5 4" /></svg>Our own rule</span>
      </div>
      <div className="flow" ref={ref} tabIndex={0} role="region" aria-label="Risk flow diagram">
        <svg viewBox={`0 0 ${w} ${height}`} height={height} role="group">
          <text className="colhead" x={X.h} y={14}>Your holdings</text><text className="colhead" x={X.d} y={14}>What they disclose</text>
          {L.parents.length > 0 && <text className="colhead" x={X.p} y={14}>Common driver</text>}
          {edges.map((e) => {
            const a = pos.get(e.source), b = pos.get(e.target)
            if (!a || !b) return null
            const on = lit.has(e.source) && lit.has(e.target)
            return <path key={`${e.source}>${e.target}`} d={curve(a, b)} fill="none" className={on ? '' : 'dim'} stroke={e.derived ? 'var(--s2)' : on ? 'var(--s1)' : 'var(--ink-3)'} strokeOpacity={on ? 0.75 : 1}
              strokeWidth={e.derived ? 2 : 1.5 + (9 * (weight.get(e.source) ?? 0)) / maxW} strokeDasharray={e.derived ? '5 5' : undefined} />
          })}
          {[...L.hs, ...L.direct, ...L.parents].map((n) => {
            const c = pos.get(n.id)!, on = lit.has(n.id), h = n.kind === 'holding'
            return (
              <g key={n.id} className={`node ${on ? '' : 'dim'}`} role="button" tabIndex={0} aria-pressed={sel === n.id} onClick={() => onSel(n.id)} onKeyDown={key(n.id)}
                aria-label={h ? `${n.label}, ${pct(n.weight)} of the portfolio, ${n.sector}` : `${n.label}, shared by ${n.holdings} holding${n.holdings === 1 ? '' : 's'}, score ${n.score.toFixed(2)}`}>
                <rect x={c.x} y={c.y - 18} width={c.w} height={36} rx={7} fill="var(--surface)" stroke={sel === n.id ? (h ? 'var(--s1)' : 'var(--s2)') : 'var(--line-strong)'} strokeWidth={sel === n.id ? 2 : 1} />
                <rect x={c.x} y={c.y - 18} width={5} height={36} rx={2.5} fill={h ? 'var(--s1)' : 'var(--s2)'} />
                <text x={c.x + 14} y={c.y - 3}>{clip(n.label, c.w - 22)}</text>
                <text className="sub num" x={c.x + 14} y={c.y + 12}>{h ? `${pct(n.weight)}  ${clip(n.sector, c.w - 76)}` : n.holdings > 1 ? `${n.holdings} holdings, score ${n.score.toFixed(2)}` : '1 holding'}</text>
              </g>
            )
          })}
        </svg>
      </div>
    </div>
  )
}

function Detail({ id, holdings, factors, edges }: { id: string; holdings: H[]; factors: F[]; edges: GEdge[] }) {
  const name = useNames()
  const h = holdings.find((x) => x.id === id)
  const f = factors.find((x) => x.id === id)
  const mine: { edge: GEdge; via?: string }[] = h
    ? edges.filter((e) => e.source === id).map((edge) => ({ edge }))
    : [...edges.filter((e) => e.target === id && !e.derived).map((edge) => ({ edge })),
       ...edges.filter((e) => e.target === id && e.derived).flatMap((d) => edges.filter((e) => e.target === d.source).map((edge) => ({ edge, via: d.source })))]
  const label = (x: string) => factors.find((n) => n.id === x)?.label ?? x
  return (
    <Card title={h ? h.label : f?.label ?? id} sub={h ? `${pct(h.weight)} of the portfolio, ${h.sector}` : f && f.holdings > 1 ? `${f.holdings} holdings, ${pct(f.breadth ?? 0)} of the portfolio, score ${f.score.toFixed(2)}${f.common !== null ? `, reported by ${pct(f.common, 0)} of companies` : ''}` : 'Disclosed by one holding'}>
      <div className="grid" style={{ gap: 16 }}>
        {mine.map(({ edge, via }) => (
          <div key={`${edge.source}${edge.target}`} style={{ display: 'grid', gap: 8 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
              <b>{name(edge.source)}</b><ArrowRight size={14} aria-hidden className="faint" /><span>{label(edge.target)}</span>
              {via && <><ArrowRight size={14} aria-hidden className="faint" /><span>{label(id)}</span><span className="tag">last step is our rule</span></>}
              {edge.direction !== null && <span className="tag">{edge.direction < 0 ? 'A rise hurts' : 'A rise helps'}{edge.grade === 'B' && ' (our rule)'}</span>}
              {edge.hedged !== null && <span className="tag">{pct(edge.hedged, 0)} hedged</span>}
              {edge.materiality !== null && <span className="tag">{pct(edge.materiality, 0)} of revenue</span>}
            </div>
            {edge.evidence_id && <One id={edge.evidence_id} />}
          </div>
        ))}
        <p className="small faint">Exposure describes a connection. It is not a forecast of loss: a company may pass costs on or hedge in ways it does not disclose.</p>
      </div>
    </Card>
  )
}

function One({ id }: { id: string }) {
  const q = useLoad(() => api.evidence(id), [id])
  const name = useNames()
  return <Loaded q={q} height={90}>{(e) => <Clip e={e} name={name(e.symbol)} />}</Loaded>
}
