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

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`/api${path}`)
  if (!res.ok) throw new Error(res.status === 404 ? 'Not found' : `Request failed (${res.status})`)
  return res.json() as Promise<T>
}

export const api = {
  documents: () => get<DocListItem[]>('/documents'),
  document: (id: string) => get<Doc>(`/documents/${id}`),
  evals: () => get<EvalSummary>('/eval'),
  pageUrl: (doc: string, page: number, chunk?: number) => `/api/documents/${doc}/pages/${page}.png${chunk ? `?chunk=${chunk}` : ''}`,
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
