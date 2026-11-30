import { api } from '../api'
import { Bars, Heat, Lines } from '../charts'
import { Card, day, Empty, Head, Loaded, Note, pct, signed, useLoad, useNames } from '../ui'

export function RiskScreen({ pid }: { pid: string }) {
  const q = useLoad(() => Promise.all([api.risk(pid), api.summary(pid)]), [pid])
  const b = useLoad(() => api.benchmark(pid), [pid])
  const st = useLoad(async () => {
    const { scenarios } = await api.instruments()
    return Promise.all(scenarios.map((s) => api.stress(pid, s.id)))
  }, [pid])
  const name = useNames()
  return (
    <div className="wrap">
      <Head title="Risk">Measured from past prices with today’s weights. The past is a guide to size, not a forecast.</Head>
      <Loaded q={q} height={300}>{([{ risk: r, note, price_coverage }, s]) => !r ? <Card><Empty title="Risk cannot be measured">{note}</Empty></Card> : (
        <>
          <dl className="stats">
            <div className="stat"><dt>Volatility a year</dt><dd className="num">{pct(r.volatility)}<small>recent forecast {pct(r.ewma_volatility)}</small></dd></div>
            <div className="stat"><dt>Worst fall</dt><dd className="num">{pct(-r.max_drawdown)}<small>over {r.days} trading days</small></dd></div>
            <div className="stat"><dt>Bad day (95% VaR)</dt><dd className="num">{pct(r.var95, 2)}<small>average beyond it {pct(r.es95, 2)}; at today’s volatility {pct(r.var95_filtered, 2)}</small></dd></div>
            <div className="stat"><dt>Very bad day (99% VaR)</dt><dd className="num">{pct(r.var99, 2)}<small>average beyond it {pct(r.es99, 2)}; at today’s volatility {pct(r.var99_filtered, 2)}</small></dd></div>
            <div className="stat"><dt>Diversification ratio²</dt><dd className="num">{r.diversification_ratio_sq.toFixed(2)}<small>1 means none</small></dd></div>
          </dl>
          {price_coverage < 0.999 && <Note>These figures cover the {pct(price_coverage, 0)} of the portfolio that has prices.</Note>}
          <div className="grid half">
            <Card title="Weight and share of risk" sub="A share of risk above the weight means the holding adds more than its size">
              <Bars names={['Weight', 'Share of risk']} items={Object.entries(r.contributions).sort((a, z) => z[1] - a[1]).slice(0, 10).map(([k, v]) => ({ key: k, label: name(k), value: s.look_through.weights[k] ?? 0, second: v }))} />
            </Card>
            <Card title="Falls from the previous high" sub={`${day(r.from)} to ${day(r.to)}`}>
              <Loaded q={b} height={260}>{({ growth: g }) => <Lines dates={g.dates} fmt={(v) => pct(v, 0)} height={250} fill zero series={[{ name: 'Fall from high', color: 'var(--s1)', values: g.drawdown }]} />}</Loaded>
              <Loaded q={st} height={120}>{(list) => (
                <div style={{ marginTop: 18 }}>
                  <h3 style={{ marginBottom: 10 }}>Past falls replayed with today’s weights</h3>
                  <Bars fmt={(v) => signed(v)} items={list.filter((x) => x.return !== null).map((x) => ({ key: x.scenario, label: x.label, value: x.return!, note: x.covered < 0.999 ? `Covers ${pct(x.covered, 0)}; no prices then for ${x.missing.map(name).join(', ')}` : undefined }))} />
                </div>
              )}</Loaded>
            </Card>
          </div>
          <Card title="How holdings move together" sub="Correlation of daily returns, largest holdings first">
            <Heat {...r.correlation} name={name} />
          </Card>
        </>
      )}</Loaded>
    </div>
  )
}

export function FundsScreen({ pid }: { pid: string }) {
  const q = useLoad(() => Promise.all([api.summary(pid), api.overlap(pid), api.instruments()]), [pid])
  const name = useNames()
  return (
    <div className="wrap">
      <Head title="Funds">What you really own once each fund is opened up.</Head>
      <Loaded q={q} height={300}>{([s, o, ins]) => {
        const rows = Object.entries(s.look_through.weights).sort((a, z) => z[1] - a[1])
        const held = new Set(Object.values(s.look_through.via_fund).flatMap((v) => Object.keys(v)))
        return <>
          {ins.funds.length === 0 ? <Note>No fund portfolios have been loaded on this server yet, so only direct holdings are shown.</Note>
            : held.size > 0 && <Note>Fund holdings are as disclosed for {day(ins.funds[0].as_of)}. Funds trade every day, so today’s holdings will differ. Stocks outside the 30 covered companies have no price history here.</Note>}
          {o.pairs.length > 0 && <Card title="Overlap between funds" sub="Weight held in the same stocks by both"><Bars max={1} items={o.pairs.map((p) => ({ key: p.a + p.b, label: `${name(p.a)} and ${name(p.b)}`, value: p.overlap }))} /></Card>}
          <Card title="Holdings after look-through" sub={held.size ? `Includes stocks inside ${held.size} fund${held.size > 1 ? 's' : ''}` : 'This portfolio holds stocks directly'}>
            <div className="scroll" tabIndex={0} role="region" aria-label="Holdings">
              <table><thead><tr><th>Stock</th><th className="r">Direct</th><th className="r">Through funds</th><th className="r">Total</th></tr></thead>
                <tbody>
                  {rows.slice(0, 60).map(([k, v]) => { const d = s.look_through.direct[k] ?? 0; return <tr key={k}><td>{name(k)}</td><td className="r">{d ? pct(d) : '–'}</td><td className="r">{v - d > 1e-6 ? pct(v - d) : '–'}</td><td className="r"><b>{pct(v)}</b></td></tr> })}
                  {s.look_through.unknown > 0.0005 && <tr><td>Could not be identified</td><td /><td /><td className="r"><b>{pct(s.look_through.unknown)}</b></td></tr>}
                  {s.look_through.cash > 0.0005 && <tr><td>Cash</td><td /><td /><td className="r"><b>{pct(s.look_through.cash)}</b></td></tr>}
                </tbody></table>
            </div>
          </Card>
        </>
      }}</Loaded>
    </div>
  )
}
