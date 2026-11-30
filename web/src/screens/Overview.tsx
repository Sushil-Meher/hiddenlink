import { Link } from 'react-router-dom'
import { FileText } from 'lucide-react'
import { api } from '../api'
import { Bars, Lines } from '../charts'
import { Card, day, Head, Loaded, Note, pct, Severity, signed, useEvidence, useLoad } from '../ui'

const PART: Record<string, string> = { diversification: 'Diversification', concentration: 'Concentration', hidden_links: 'Hidden links', risk_drawdown: 'Risk and falls', fund_overlap: 'Fund overlap' }

export default function Overview({ pid }: { pid: string }) {
  const s = useLoad(() => api.summary(pid), [pid])
  const i = useLoad(() => api.insights(pid), [pid])
  const b = useLoad(() => api.benchmark(pid), [pid])
  const show = useEvidence()
  const st = useLoad(() => api.status(), [])
  const tri = st.data?.benchmarks === 'total return'
  return (
    <div className="wrap">
      <Head title="Overview">How this portfolio is built, what stands out, and the evidence behind it.</Head>
      <div className="grid two">
        <Card title="Portfolio health" sub="A transparent diagnostic, not a prediction">
          <Loaded q={s} height={240}>{({ health }) => health.score === null ? <p className="muted">{health.note}</p> : (
            <>
              <div className="health">
                <p className="score num">{health.score.toFixed(0)}<small> / 100</small></p>
                <div>{health.parts.map((p) => (
                  <div className="part" key={p.name}>
                    <span>{PART[p.name] ?? p.name}</span>
                    <span className="track" aria-hidden><i style={{ width: `${p.points === null ? 0 : (100 * p.points) / p.out_of}%` }} /></span>
                    <span className="r num muted">{p.points === null ? 'n/a' : `${p.points.toFixed(0)} / ${p.out_of}`}</span>
                    <p>{p.reason}</p>
                  </div>
                ))}</div>
              </div>
              {health.note && <p className="small faint" style={{ marginTop: 12 }}>{health.note.replace('hidden_links', 'hidden links').replace('fund_overlap', 'fund overlap')}. The rest is scaled to 100.</p>}
            </>
          )}</Loaded>
        </Card>
        <Card title="What stands out" sub="Fixed rules, with the number that triggered each">
          <Loaded q={i} height={240}>{({ insights }) => insights.length === 0 ? <p className="muted">Nothing crosses the limits used here.</p> : (
            <div>{insights.map((x) => (
              <article className="insight" key={x.id}>
                <Severity level={x.severity} />
                <div>
                  <h3>{x.title}</h3><p>{x.detail}</p>
                  {x.evidence_ids.length > 0 && <div className="ev"><button className="btn quiet small" onClick={() => show(x.evidence_ids, x.title)}><FileText size={14} aria-hidden /> {x.evidence_ids.length} source{x.evidence_ids.length > 1 ? 's' : ''}</button><Link className="btn quiet small" to="/links">See the links</Link></div>}
                </div>
              </article>
            ))}</div>
          )}</Loaded>
        </Card>
      </div>

      <Loaded q={b} height={90}>{({ comparisons: c }) => c.NIFTY500 ? (
        <dl className="stats">
          <div className="stat"><dt>Return a year</dt><dd className="num">{signed(c.NIFTY500.portfolio_cagr)}<small>Nifty 500: {signed(c.NIFTY500.benchmark_cagr)}</small></dd></div>
          <div className="stat"><dt>Volatility</dt><dd className="num">{pct(c.NIFTY500.portfolio_vol)}<small>Nifty 500: {pct(c.NIFTY500.benchmark_vol)}</small></dd></div>
          <div className="stat"><dt>Worst fall</dt><dd className="num">{pct(-c.NIFTY500.portfolio_max_drawdown)}<small>Nifty 500: {pct(-c.NIFTY500.benchmark_max_drawdown)}</small></dd></div>
          <div className="stat"><dt>Beta to Nifty 500</dt><dd className="num">{c.NIFTY500.beta.toFixed(2)}<small>Nifty 50: {c.NIFTY50.beta.toFixed(2)}</small></dd></div>
          <div className="stat"><dt>Tracking error</dt><dd className="num">{pct(c.NIFTY500.tracking_error)}<small>against Nifty 500</small></dd></div>
        </dl>
      ) : <Note>There is not enough price history to compare with an index.</Note>}</Loaded>

      <div className="grid two">
        <Card title="Growth of ₹100" sub={tri ? 'Today’s weights held throughout, against total return indices. Both include dividends.' : 'Today’s weights held throughout, against price indices without dividends. Stock prices include dividends, so this flatters the portfolio slightly.'}>
          <Loaded q={b} height={290}>{({ growth: g }) => g.dates.length === 0 ? <p className="muted">No prices to show.</p> : (
            <Lines dates={g.dates} fmt={(v) => v.toFixed(0)} height={270} series={[
              { name: 'This portfolio', color: 'var(--s1)', values: g.portfolio }, { name: 'Nifty 500', color: 'var(--s2)', values: g.NIFTY500 }, { name: 'Nifty 50', color: 'var(--s3)', values: g.NIFTY50 }]} />
          )}</Loaded>
        </Card>
        <Card title="Sectors" sub="After looking inside funds">
          <Loaded q={s} height={240}>{(d) => <Bars items={Object.entries(d.sectors).slice(0, 10).map(([k, v]) => ({ key: k, label: k, value: v }))} />}</Loaded>
        </Card>
      </div>
      <Loaded q={s} height={20}>{(d) => <p className="small faint">Prices to {day(d.as_of)}. {d.coverage.unknown > 0.0005 ? `${pct(d.coverage.unknown)} of the portfolio could not be identified. ` : ''}Nothing here is advice to buy, sell or hold.</p>}</Loaded>
    </div>
  )
}
