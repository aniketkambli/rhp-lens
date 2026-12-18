import { useRef, useState, type ReactNode } from 'react'
import { ask, STATIC, type AnswerResult, type Doc, type Passage } from '../lib/api'
import { SourceChip, type Target } from './Viewer'

interface Turn {
  question: string
  text: string
  passages: Passage[]
  result?: AnswerResult
  error?: string
  streaming: boolean
}

/** Render "[3]" markers in the answer as page chips that open the cited passage. */
function withCitations(text: string, passages: Passage[], open: (t: Target) => void): ReactNode[] {
  return text.split(/(\[\d+\])/g).map((part, i) => {
    const m = part.match(/^\[(\d+)\]$/)
    const p = m ? passages[Number(m[1]) - 1] : undefined
    if (!m) return part
    if (!p) return <span key={i} className="text-herring" title="This citation doesn't match a retrieved passage">{part}</span>
    return (
      <span key={i} className="mx-0.5">
        <SourceChip page={p.page_start} section={p.section} onOpen={() => open({ page: p.page_start, chunk: p.id, label: p.section })} />
      </span>
    )
  })
}

export function Ask({ doc, open }: { doc: Doc; open: (t: Target) => void }) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [question, setQuestion] = useState('')
  const busy = turns.some((t) => t.streaming)
  const abort = useRef<AbortController | null>(null)

  const update = (patch: Partial<Turn>) => setTurns((ts) => ts.map((t, i) => (i === ts.length - 1 ? { ...t, ...patch } : t)))

  async function submit(q: string) {
    q = q.trim()
    if (q.length < 3 || busy) return
    setQuestion('')
    setTurns((ts) => [...ts, { question: q, text: '', passages: [], streaming: true }])
    abort.current = new AbortController()
    let text = ''
    try {
      for await (const ev of ask(doc.id, q, abort.current.signal)) {
        if (ev.type === 'sources') update({ passages: ev.passages })
        else if (ev.type === 'delta') update({ text: (text += ev.text) })
        else if (ev.type === 'done') update({ result: ev.answer, text: ev.answer.answer, streaming: false })
        else if (ev.type === 'error') update({ error: ev.message, streaming: false })
      }
      update({ streaming: false })
    } catch (e) {
      update({ error: (e as Error).message, streaming: false })
    }
  }

  return (
    <div>
      {turns.length === 0 && (
        <div className="mb-5">
          <p className="mb-3 max-w-[70ch] text-[14.5px] text-ink-2">
            Ask anything about this offer document. Answers come only from the RHP's own text, and every sentence links to the page it's from.
          </p>
          <div className="flex flex-wrap gap-2">
            {doc.suggested.map((s) => (
              <button key={s} onClick={() => submit(s)} className="rounded border border-rule bg-sheet px-3 py-1.5 text-left text-[14px] hover:border-ink">
                {s}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-6">
        {turns.map((t, i) => (
          <article key={i} className="border-l-2 border-rule pl-4">
            <h3 className="font-medium">{t.question}</h3>
            {t.error ? (
              <p className="mt-2 text-[14.5px] text-herring">{t.error}</p>
            ) : (
              <div className={`mt-2 max-w-[75ch] whitespace-pre-wrap text-[15px] leading-relaxed ${t.streaming ? 'caret' : ''}`}>
                {t.text ? withCitations(t.text, t.passages, open) : t.streaming ? <span className="text-slate">Searching {doc.pages} pages…</span> : null}
              </div>
            )}
            {t.result && (
              <p className="mt-2 text-[13px] text-slate">
                {t.result.grounded
                  ? t.result.not_found
                    ? 'Not found in the retrieved passages, so no answer was made up.'
                    : `Every sentence is backed by a cited passage (${t.result.cited.length} of ${t.passages.length} retrieved passages used).`
                  : 'Some sentences have no citation. Check them against the RHP.'}
              </p>
            )}
            {t.passages.length > 0 && !t.streaming && (
              <details className="mt-2 text-[13px]">
                <summary className="cursor-pointer text-slate hover:text-ink">Retrieved passages ({t.passages.length})</summary>
                <ol className="mt-2 space-y-2">
                  {t.passages.map((p, n) => (
                    <li key={p.id} className="rounded border border-rule bg-sheet p-2.5">
                      <div className="mb-1 flex items-center gap-2">
                        <SourceChip n={n + 1} page={p.page_start} section={p.section} onOpen={() => open({ page: p.page_start, chunk: p.id, label: p.section })} />
                        <span className="text-slate">{p.section}</span>
                      </div>
                      <p className="line-clamp-3 text-ink-2">{p.text}</p>
                    </li>
                  ))}
                </ol>
              </details>
            )}
          </article>
        ))}
      </div>

      {STATIC ? (
        <div className="mt-6 rounded border border-rule bg-sheet p-4 text-[14px]">
          {doc.suggested.some((s) => !turns.some((t) => t.question === s)) && turns.length > 0 && (
            <div className="mb-3 flex flex-wrap gap-2">
              {doc.suggested.filter((s) => !turns.some((t) => t.question === s)).map((s) => (
                <button key={s} disabled={busy} onClick={() => submit(s)} className="rounded border border-rule bg-paper px-3 py-1.5 text-left text-[14px] hover:border-ink disabled:opacity-40">
                  {s}
                </button>
              ))}
            </div>
          )}
          <p className="text-slate">
            This online demo replays answers recorded from the live app (Claude Haiku 5.5, about $0.001 each). To ask your own questions,{' '}
            <a href="https://github.com/aniketkambli/rhp-lens" className="text-ink underline">run it from GitHub</a>.
          </p>
        </div>
      ) : (
      <form
        onSubmit={(e) => {
          e.preventDefault()
          submit(question)
        }}
        className="sticky bottom-4 mt-6 flex gap-2 rounded border border-rule bg-sheet p-2 shadow-[0_2px_10px_rgba(20,33,61,.08)]"
      >
        <label htmlFor="q" className="sr-only">Your question</label>
        <input
          id="q"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={500}
          placeholder="Ask about the business, the offer, the risks…"
          className="min-w-0 flex-1 px-2 text-[15px] outline-none"
        />
        <button disabled={busy || question.trim().length < 3} className="rounded bg-ink px-4 py-2 text-[14px] font-medium text-white disabled:opacity-40">
          {busy ? 'Answering…' : 'Ask'}
        </button>
      </form>
      )}
    </div>
  )
}
