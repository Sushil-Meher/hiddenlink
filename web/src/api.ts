// Typed client for the HiddenLink API. Every number shown in the app comes from here.

export type Part = { name: string; points: number | null; out_of: number; reason: string }
export type Health = { score: number | null; parts: Part[]; note: string | null }
export type LookThrough = { weights: Record<string, number>; direct: Record<string, number>; via_fund: Record<string, Record<string, number>>; unknown: number; cash: number }
export type Summary = {
  as_of: string; health: Health; weights: Record<string, number>; look_through: LookThrough; sectors: Record<string, number>
  groups: Record<string, number>; unpriced: string[]; coverage: { prices: number; disclosures: number; unknown: number }
}
export type Risk = {
  days: number; from: string; to: string; volatility: number; ewma_volatility: number; max_drawdown: number; var95: number; es95: number
  var99: number; es99: number; var95_filtered: number; var99_filtered: number; cagr: number; diversification_ratio_sq: number; hhi: number; effective_holdings: number
  contributions: Record<string, number>; correlation: { symbols: string[]; matrix: number[][] }
}
export type Comparison = {
  days: number; portfolio_cagr: number; benchmark_cagr: number; portfolio_vol: number; benchmark_vol: number; beta: number
  tracking_error: number; correlation: number; portfolio_max_drawdown: number; benchmark_max_drawdown: number
}
export type Growth = { dates: string[]; portfolio: number[]; NIFTY50: number[]; NIFTY500: number[]; drawdown: number[] }
export type Insight = { id: string; severity: 'high' | 'medium' | 'info'; title: string; detail: string; evidence_ids: string[] }
export type GNode =
  | { id: string; kind: 'holding'; label: string; weight: number; sector: string; read: boolean }
  | { id: string; kind: 'factor'; label: string; type: string; breadth: number | null; hidden: number; score: number; common: number | null; holdings: number; disclosed: boolean }
export type GEdge = { source: string; target: string; derived: boolean; evidence_id: string | null; direction: number | null; hedged: number | null; materiality: number | null; grade: string | null }
export type Graph = { nodes: GNode[]; edges: GEdge[]; coverage: number; unread: string[] }
export type Evidence = { id: string; symbol: string; factor: string; quote: string; page: number; document: string; amount: number | null; unit: string | null; method: string; reviewed_by: string }
export type Answer = {
  status: 'answered' | 'not_enough_evidence' | 'advice_declined'; lead: string; sentences: { text: string; facts: string[] }[]
  facts: { id: string; text: string; evidence: string[] }[]; tools: { tool: string; ok: boolean; args?: Record<string, string> }[]
  verifier: { removed: number; problems: string[] }; model: string; notes: string[]; seconds: number
}
export type Instruments = {
  stocks: { symbol: string; name: string; sector: string }[]; funds: { code: string; name: string; as_of: string; category: string }[]
  scenarios: { id: string; label: string }[]; others: Record<string, string>
}
export type Stress = { scenario: string; label: string; missing: string[]; covered: number; return: number | null; by_holding: Record<string, number>; note: string }
export type E1 = { split: string; companies: string[]; precision: [number, number]; recall: [number, number]; amount: [number, number]; direction: [number, number]; hedge: [number, number]; note: string; labels: string }
export type ScoreRow = { id: string; question: string; target: string; result: string; verdict: string }
export type Scorecard = { rows: ScoreRow[]; not_run: string[]; labels: string; questions: string }
export type Evaluation = {
  results: Record<string, unknown>; evidence: { total: number; checked_by_person: number; by_grade: Record<string, number> }
  companies_read: string[]; companies_not_read: string[]
}
export type Status = { status: string; version: string; prices_to: string; companies: number; companies_read: number; funds: number; llm_enabled: boolean; benchmarks: string }
export type Sample = { id: string; name: string; description: string; csv: string }

export class ApiError extends Error {
  status: number
  code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

const read = (k: string) => { try { return sessionStorage.getItem(k) } catch { return null } }
const write = (k: string, v: string | null) => { try { if (v === null) sessionStorage.removeItem(k); else sessionStorage.setItem(k, v) } catch { /* private window */ } }
export const session = {
  get portfolio() { return read('hl-portfolio') },
  set portfolio(v: string | null) { write('hl-portfolio', v) },
  get name() { return read('hl-name') },
  set name(v: string | null) { write('hl-name', v) },
  get key(): string { return read('hl-key') || 'demo-key' },
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  let r: Response
  try {
    r = await fetch(`/api/v1${path}`, { ...init, headers: { 'X-API-Key': session.key, ...init.headers } })
  } catch {
    throw new ApiError(0, 'offline', 'The HiddenLink server is not reachable. Check that it is running.')
  }
  if (r.status === 204) return undefined as T
  const body = await r.json().catch(() => null)
  if (!r.ok) throw new ApiError(r.status, body?.error?.code ?? 'error', body?.error?.message ?? `The server returned an error (${r.status}).`)
  return body as T
}
const post = <T,>(path: string, body: unknown, headers: Record<string, string> = {}) =>
  call<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(body) })

const p = (id: string) => `/portfolio/${encodeURIComponent(id)}`
export const api = {
  status: () => call<Status>('/health'),
  samples: () => call<{ samples: Sample[] }>('/samples'),
  instruments: () => call<Instruments>('/instruments'),
  upload: (csv: Blob, name: string) => {
    const f = new FormData()
    f.append('file', csv, name)
    return call<{ portfolio_id: string; holdings: number }>('/portfolio/upload', { method: 'POST', body: f })
  },
  summary: (id: string) => call<Summary>(`${p(id)}/summary`),
  risk: (id: string) => call<{ risk: Risk | null; price_coverage: number; note: string | null }>(`${p(id)}/risk`),
  benchmark: (id: string) => call<{ comparisons: Record<string, Comparison>; growth: Growth }>(`${p(id)}/benchmark`),
  overlap: (id: string) => call<{ pairs: { a: string; b: string; overlap: number }[] }>(`${p(id)}/funds/overlap`),
  graph: (id: string) => call<Graph>(`${p(id)}/graph`),
  insights: (id: string) => call<{ insights: Insight[] }>(`${p(id)}/insights`),
  ask: (id: string, question: string) => post<Answer>(`${p(id)}/ask`, { question }),
  stress: (id: string, scenario: string) => post<Stress>('/stress-test', { portfolio_id: id, scenario }),
  evidence: (id: string) => call<Evidence>(`/evidence/${encodeURIComponent(id)}`),
  evaluation: () => call<Evaluation>('/evaluation'),
  switchAssistant: (enabled: boolean, admin: string) => post<{ llm_enabled: boolean }>('/assistant/switch', { enabled }, { 'X-Admin-Key': admin }),
}
