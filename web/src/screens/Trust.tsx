import { useState } from 'react'
import { ExternalLink, Power } from 'lucide-react'
import { api, ApiError, type Scorecard } from '../api'
import { Card, day, GRADES, Head, Loaded, Note, useLoad, useNames } from '../ui'

const TESTS: Record<string, string> = {
  E1: 'Reading the reports', E2: 'Answering questions', E3: 'Catching wrong answers',
  E4: 'Links seen in later prices', E5: 'Health score', E6: 'Risk forecasts',
}
const KIND: Record<string, string> = { met: 'v-met', missed: 'v-missed', 'partly met': 'v-partly' }

export default function Trust() {
  const q = useLoad(() => Promise.all([api.evaluation(), api.status()]), [])
  const name = useNames()
  return (
    <div className="wrap">
      <Head title="Trust" action={<a className="btn" href="/api/v1/docs" target="_blank" rel="noreferrer">API documentation <ExternalLink size={15} aria-hidden /></a>}>What has been checked, what has not, and how to switch the AI off.</Head>
      <Loaded q={q} height={300}>{([e, s]) => {
        const card = e.results.scorecard as Scorecard | undefined
        return <>
          <dl className="stats">
            <div className="stat"><dt>Reports read</dt><dd className="num">{s.companies_read}<small>of {s.companies} companies</small></dd></div>
            <div className="stat"><dt>Evidence items</dt><dd className="num">{e.evidence.total}<small>{e.evidence.checked_by_person} checked by a person</small></dd></div>
            <div className="stat"><dt>Fund portfolios</dt><dd className="num">{s.funds}<small>loaded</small></dd></div>
            <div className="stat"><dt>Prices to</dt><dd style={{ fontSize: 19 }}>{day(s.prices_to)}<small>Yahoo Finance, unofficial</small></dd></div>
          </dl>
          <Card title="Evaluation" sub="Every target was written down before the test was run. Misses are shown as misses.">
              {card ? <>
                <div className="scroll" tabIndex={0} role="region" aria-label="Evaluation results">
                  <table className="scorecard"><thead><tr><th>Check</th><th>Target</th><th>Result</th><th>Verdict</th></tr></thead>
                    {Object.entries(TESTS).map(([id, title]) => {
                      const rows = card.rows.filter((r) => r.id === id)
                      return rows.length > 0 && <tbody key={id}>
                        <tr className="group"><th colSpan={4} scope="colgroup">{id} · {title}</th></tr>
                        {rows.map((r, i) => <tr key={i}><td>{r.question}</td><td className="muted">{r.target}</td><td className="num">{r.result}</td>
                          <td><span className={`tag ${KIND[r.verdict] ?? ''}`}>{r.verdict}</span></td></tr>)}
                      </tbody>
                    })}
                  </table>
                </div>
                <h3 style={{ marginTop: 16 }}>Not run</h3>
                <ul className="muted small" style={{ display: 'grid', gap: 4, paddingLeft: 18, listStyle: 'disc' }}>{card.not_run.map((x) => <li key={x}>{x}</li>)}</ul>
                <p className="small faint" style={{ marginTop: 12 }}>{card.labels} {card.questions}</p>
              </> : <Note>No evaluation results have been produced yet.</Note>}
          </Card>
          <div className="grid half">
            <Switch on={s.llm_enabled} done={q.retry} />
            <Card title="Evidence by grade">
              <table><tbody>{Object.entries(GRADES).map(([k, v]) => <tr key={k}><td><b>{k}</b></td><td>{v}</td><td className="r">{e.evidence.by_grade[k] ?? 0}</td></tr>)}</tbody></table>
            </Card>
          </div>
          <div className="grid half">
            <Card title="Companies" sub="Not read means unknown, never safe">
              <h3>Read</h3><p className="muted" style={{ marginBottom: 12 }}>{e.companies_read.map(name).join(', ') || 'None yet'}</p>
              <h3>Not read</h3><p className="muted">{e.companies_not_read.map(name).join(', ') || 'None'}</p>
            </Card>
            <Card title="Known limits">
              <ul className="muted" style={{ display: 'grid', gap: 8, paddingLeft: 18, listStyle: 'disc' }}>
                <li>Exposures come from annual reports for 2024-25 and may have changed since.</li>
                <li>Many reports give the commodity-risk heading without amounts, so most links have no hedge figure.</li>
                <li>Links such as jet fuel to crude oil are our own rule. They are drawn with a dashed line.</li>
                <li>Hidden-link scores count a risk for less when most of the 30 companies read report it. With other companies, the scores would change.</li>
                <li>Returns use today’s weights throughout, which is not how the portfolio was really held.</li>
                <li>The answer checker confirms numbers and company names, not meaning: an added “not” would pass.</li>
                <li>The health score describes the portfolio. In testing it did not predict later falls better than plain concentration.</li>
                <li>This tool describes risk. It gives no advice and makes no price prediction.</li>
              </ul>
            </Card>
          </div>
        </>
      }}</Loaded>
    </div>
  )
}

function Switch({ on, done }: { on: boolean; done: () => void }) {
  const [key, setKey] = useState('')
  const [msg, setMsg] = useState('')
  const flip = async () => {
    setMsg('')
    try { await api.switchAssistant(!on, key); setKey(''); done() } catch (e) { setMsg(e instanceof ApiError ? e.message : 'Something went wrong.') }
  }
  return (
    <Card title="AI switch" sub="Stops every AI model call at once. Everything else keeps working.">
      <p style={{ marginBottom: 12 }}>AI answers are <b>{on ? 'on' : 'off'}</b>.</p>
      <form style={{ display: 'grid', gap: 8 }} onSubmit={(e) => { e.preventDefault(); flip() }}>
        <label className="small muted" htmlFor="admin">Admin key</label>
        <input id="admin" className="field" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
        <button className="btn" disabled={!key}><Power size={15} aria-hidden /> Switch AI {on ? 'off' : 'on'}</button>
      </form>
      {msg && <div style={{ marginTop: 10 }}><Note>{msg}</Note></div>}
    </Card>
  )
}
