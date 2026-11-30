import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { scaleLinear } from 'd3-scale'
import { area, line } from 'd3-shape'
import { day, pct } from './ui'

export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [w, set] = useState(640)
  useEffect(() => {
    if (!ref.current) return
    const o = new ResizeObserver(([e]) => set(Math.max(260, e.contentRect.width)))
    o.observe(ref.current)
    return () => o.disconnect()
  }, [])
  return [ref, w] as const
}

export type Series = { name: string; color: string; values: number[]; dash?: boolean }

/** Line chart with crosshair, keyboard reading and a table view. One axis only. */
export function Lines({ dates, series, fmt, height = 250, fill = false, zero = false }: { dates: string[]; series: Series[]; fmt: (v: number) => string; height?: number; fill?: boolean; zero?: boolean }) {
  const [ref, w] = useWidth<HTMLDivElement>()
  const [at, setAt] = useState<number | null>(null)
  const [table, setTable] = useState(false)
  const id = useId()
  const m = { t: 8, r: 12, b: 24, l: 46 }
  const n = dates.length
  const { x, y, ticks } = useMemo(() => {
    const all = series.flatMap((s) => s.values)
    const y = scaleLinear().domain([Math.min(...all), zero ? 0 : Math.max(...all)]).nice(4).range([height - m.b, m.t])
    return { x: scaleLinear().domain([0, n - 1]).range([m.l, w - m.r]), y, ticks: y.ticks(4) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [series, w, height, n])
  const path = line<number>().x((_, i) => x(i)).y((d) => y(d))
  const wash = area<number>().x((_, i) => x(i)).y0(y(0)).y1((d) => y(d))
  const years = useMemo(() => {
    const out: { i: number; label: string }[] = []
    dates.forEach((d, i) => { if (i > 0 && d.slice(0, 4) !== dates[i - 1].slice(0, 4)) out.push({ i, label: d.slice(0, 4) }) })
    return out
  }, [dates])
  const pick = (clientX: number, el: Element) => setAt(Math.max(0, Math.min(n - 1, Math.round(x.invert(clientX - el.getBoundingClientRect().left)))))
  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'start' }}>
        <div className="legend">{series.length > 1 && series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}</div>
        <button className="btn quiet small" aria-pressed={table} onClick={() => setTable(!table)}>{table ? 'Show chart' : 'Show table'}</button>
      </div>
      {table ? (
        <div className="scroll" style={{ maxHeight: height }} tabIndex={0} role="region" aria-label="Chart data">
          <table><thead><tr><th>Month end</th>{series.map((s) => <th key={s.name} className="r">{s.name}</th>)}</tr></thead>
            <tbody>{dates.map((d, i) => (i === n - 1 || dates[i + 1].slice(0, 7) !== d.slice(0, 7)) && <tr key={d}><td>{day(d)}</td>{series.map((s) => <td key={s.name} className="r">{fmt(s.values[i])}</td>)}</tr>)}</tbody></table>
        </div>
      ) : (
        <div className="chart" ref={ref}>
          <svg height={height} role="img" aria-labelledby={id} tabIndex={0}
            onPointerMove={(e) => pick(e.clientX, e.currentTarget)} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
            onKeyDown={(e) => { const s = e.key === 'ArrowRight' ? 5 : e.key === 'ArrowLeft' ? -5 : 0; if (s) { e.preventDefault(); setAt((v) => Math.max(0, Math.min(n - 1, (v ?? n - 1) + s))) } }}>
            <title id={id}>{series.map((s) => `${s.name}: ${fmt(s.values[0])} on ${day(dates[0])} to ${fmt(s.values[n - 1])} on ${day(dates[n - 1])}`).join('. ')}</title>
            {ticks.map((t) => <g key={t}><line className="gridline" x1={m.l} x2={w - m.r} y1={y(t)} y2={y(t)} /><text className="axis" x={m.l - 8} y={y(t)} dy="0.32em" textAnchor="end">{fmt(t)}</text></g>)}
            {years.map((t) => <text key={t.label} className="axis" x={x(t.i)} y={height - 6} textAnchor="middle">{t.label}</text>)}
            {fill && <path d={wash(series[0].values) ?? ''} fill={series[0].color} opacity={0.12} />}
            {[...series].reverse().map((s) => <path key={s.name} d={path(s.values) ?? ''} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />)}
            {at !== null && <g><line x1={x(at)} x2={x(at)} y1={m.t} y2={height - m.b} stroke="var(--line-strong)" />{series.map((s) => <circle key={s.name} cx={x(at)} cy={y(s.values[at])} r={4.5} fill={s.color} stroke="var(--surface)" strokeWidth={2} />)}</g>}
          </svg>
          {at !== null && (
            <div className="tip" aria-live="polite" style={{ top: 8, left: x(at) > w / 2 ? undefined : x(at) + 12, right: x(at) > w / 2 ? w - x(at) + 12 : undefined }}>
              {day(dates[at])}
              {series.map((s) => <div key={s.name}><i style={{ background: s.color }} /><b>{fmt(s.values[at])}</b> {s.name}</div>)}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export type BarItem = { key: string; label: string; value: number; second?: number; note?: ReactNode }

/** Horizontal bars with the value at the end of the row. Optional second bar for a paired measure. */
export function Bars({ items, color = 'var(--s1)', color2 = 'var(--s2)', names, fmt = (v) => pct(v), max }: { items: BarItem[]; color?: string; color2?: string; names?: [string, string]; fmt?: (v: number) => string; max?: number }) {
  const top = max ?? Math.max(...items.flatMap((i) => [Math.abs(i.value), Math.abs(i.second ?? 0)]), 1e-9)
  return (
    <div>
      {names && <div className="legend"><span><i className="box" style={{ background: color }} />{names[0]}</span><span><i className="box" style={{ background: color2 }} />{names[1]}</span></div>}
      <ul className="bars">
        {items.map((i) => (
          <li key={i.key} className={`bar ${i.second !== undefined ? 'pair' : ''}`} title={`${i.label}: ${fmt(i.value)}${i.second !== undefined ? `, ${fmt(i.second)}` : ''}`}>
            <span className="name">{i.label}</span>
            <span className="num muted">{fmt(i.value)}{i.second !== undefined && <> <span className="faint">/</span> {fmt(i.second)}</>}</span>
            <span className="lane" aria-hidden><i style={{ width: `${(100 * Math.abs(i.value)) / top}%`, background: color }} />{i.second !== undefined && <i style={{ width: `${(100 * Math.abs(i.second)) / top}%`, background: color2 }} />}</span>
            {i.note && <span className="small faint" style={{ gridColumn: '1 / 3' }}>{i.note}</span>}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Correlation grid: blue positive, red negative, grey at zero, with the number always printed. */
export function Heat({ symbols, matrix, name }: { symbols: string[]; matrix: number[][]; name: (s: string) => string }) {
  const bg = (v: number) => `color-mix(in oklab, ${v >= 0 ? 'var(--s1)' : 'var(--neg)'} ${Math.round(Math.min(1, Math.abs(v)) * 78)}%, var(--mid))`
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label="Correlation table">
      <div className="heat" role="table" style={{ gridTemplateColumns: `112px repeat(${symbols.length}, minmax(34px, 1fr))` }}>
        <span />
        {symbols.map((s) => <span key={s} className="top" title={name(s)}>{s}</span>)}
        {symbols.map((r, i) => [
          <span key={r} className="lab" title={name(r)}>{r}</span>,
          ...symbols.map((c, j) => i === j
            ? <span key={c} style={{ background: 'var(--sunken)' }} aria-hidden />
            : <span key={c} title={`${name(r)} and ${name(c)}: ${matrix[i][j].toFixed(2)}`} style={{ background: bg(matrix[i][j]), color: Math.abs(matrix[i][j]) > 0.62 ? '#fff' : 'var(--ink)' }}>{matrix[i][j].toFixed(2)}</span>),
        ])}
      </div>
    </div>
  )
}
