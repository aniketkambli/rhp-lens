export interface Source {
  chunk_id: number
  section: string
  page_start: number
  page_end: number
  excerpt: string
}

export interface Flag {
  title: string
  severity: 'high' | 'medium' | 'low'
  detail: string
  sources: Source[]
}

export interface Area {
  key: string
  title: string
  summary: string
  flags: Flag[]
}

export interface Counts {
  high: number
  medium: number
  low: number
}

export interface IssueSummary {
  company: string
  business: string
  sector: string
  price_band: string | null
  total_offer_size: string | null
  fresh_issue: string | null
  offer_for_sale: string | null
  lead_managers: string[]
  exchanges: string[]
  key_financials: { label: string; value: string; period: string }[]
  sources: Source[]
}

export interface DocListItem {
  id: string
  company: string
  pages: number
  filing_url: string
  business: string | null
  sector: string | null
  total_offer_size: string | null
  price_band: string | null
  counts: Counts | null
}

export interface Doc {
  id: string
  company: string
  pages: number
  chunks: number
  source_url: string
  filing_url: string
  sections: { name: string; start_page: number; end_page: number }[]
  summary: IssueSummary | null
  report: { areas: Area[]; counts: Counts } | null
  suggested: string[]
}

export interface Passage {
  id: number
  doc_id: string
  section: string
  page_start: number
  page_end: number
  text: string
  score: number
}

export interface AnswerResult {
  question: string
  answer: string
  passages: Passage[]
  cited: number[]
  grounded: boolean
  not_found: boolean
  invalid_citations: number[]
}

export type AskEvent =
  | { type: 'sources'; passages: Passage[]; trace_id: string }
  | { type: 'delta'; text: string }
  | { type: 'done'; answer: AnswerResult; cost_usd: number }
  | { type: 'error'; message: string }

/**
 * The online demo is a static snapshot: the same pages, reading JSON files exported
 * from the API (scripts/export_static.py) instead of calling a server.
 */
export const STATIC = import.meta.env.VITE_STATIC === '1'

async function get<T>(path: string): Promise<T> {
  const res = await fetch(STATIC ? `/data${path}.json` : `/api${path}`)
  if (!res.ok) throw new Error(res.status === 404 ? 'Not found' : `Request failed (${res.status})`)
  return res.json() as Promise<T>
}

export const api = {
  documents: () => get<DocListItem[]>('/documents'),
  document: (id: string) => get<Doc>(`/documents/${id}`),
  evals: () => get<EvalSummary>('/eval'),
  financials: (id: string) => get<Financials>(`/documents/${id}/financials`).catch((): Financials => ({ available: false })),
  compare: () => get<CompareRow[]>('/compare'),
  pageUrl: (doc: string, page: number, chunk?: number) =>
    STATIC
      ? `/data/pages/${doc}/${page}${chunk ? `-c${chunk}` : ''}.jpg`
      : `/api/documents/${doc}/pages/${page}.png${chunk ? `?chunk=${chunk}` : ''}`,
}

export interface FinPoint { period: string; fiscal_year: boolean; crore: number | null }
export interface FinMetric { name: string; label_in_rhp: string; page: number; unit_in_rhp: string; points: FinPoint[] }
export interface Financials {
  available: boolean
  section_pages?: number[]
  metrics?: Partial<Record<'revenue' | 'total_income' | 'profit' | 'equity' | 'borrowings', FinMetric>>
  rejected?: Record<string, string>
}

export interface CompareRow {
  id: string
  company: string
  sector: string | null
  total_offer_size: string | null
  counts: Counts | null
  fiscal_year: string | null
  revenue_label: string | null
  revenue: number | null
  growth: number | null
  profit: number | null
  margin: number | null
  equity: number | null
  equity_period: string | null
  pages: number[]
}

export interface EvalSummary {
  available: boolean
  generated_at?: string
  dataset?: { questions: number; documents: number; unanswerable: number; description: string }
  retrieval?: { mode: string; label: string; recall_at_1: number; recall_at_5: number; recall_at_8: number; mrr: number; p50_ms: number }[]
  answers?: { mode: string; label: string; correctness: number; citation_accuracy: number; grounded: number; refusal_accuracy: number | null; p50_ms: number; cost_per_answer_usd: number }[]
  notes?: string[]
}

/** POST /api/ask and yield server-sent events as they arrive. */
export async function* ask(docId: string, question: string, signal?: AbortSignal): AsyncGenerator<AskEvent> {
  if (STATIC) {
    yield* replay(docId, question, signal)
    return
  }
  const res = await fetch('/api/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ doc_id: docId, question }),
    signal,
  })
  if (!res.ok || !res.body) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail ?? `Request failed (${res.status})`)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let idx
    while ((idx = buffer.indexOf('\n\n')) >= 0) {
      const raw = buffer.slice(0, idx)
      buffer = buffer.slice(idx + 2)
      if (raw.startsWith('data: ')) yield JSON.parse(raw.slice(6)) as AskEvent
    }
  }
}

interface Recorded {
  passages: Passage[]
  answer: AnswerResult
  cost_usd: number
}

const recorded = new Map<string, Promise<Record<string, Recorded>>>()

/** Static demo: replay an answer recorded from the live app (scripts/record_answers.py). */
async function* replay(docId: string, question: string, signal?: AbortSignal): AsyncGenerator<AskEvent> {
  if (!recorded.has(docId)) recorded.set(docId, fetch(`/data/answers/${docId}.json`).then((r) => (r.ok ? r.json() : {})))
  const rec = (await recorded.get(docId)!)[question]
  if (!rec) throw new Error('The online demo replays recorded answers to the suggested questions only.')
  yield { type: 'sources', passages: rec.passages, trace_id: '' }
  const words = rec.answer.answer.split(/(?<=\s)/)
  for (let i = 0; i < words.length; i += 3) {
    if (signal?.aborted) return
    await new Promise((r) => setTimeout(r, 25))
    yield { type: 'delta', text: words.slice(i, i + 3).join('') }
  }
  yield { type: 'done', answer: rec.answer, cost_usd: rec.cost_usd }
}
