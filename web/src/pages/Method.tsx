import { api } from '../lib/api'
import { useFetch } from '../lib/useFetch'

const pct = (v: number | null | undefined) => (v == null ? '–' : `${(v * 100).toFixed(1)}%`)
const ms = (v: number | null | undefined) => (v == null ? '–' : v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`)

const STEPS = [
  ['Split by chapter', "SEBI's rules fix the chapters of every RHP (Risk Factors, Objects of the Offer, Outstanding Litigation…). Pages are assigned to chapters from their headings, then cut into passages of about 1,400 characters that never cross a chapter boundary, each with its page range."],
  ['Search two ways', 'A question runs as a keyword search (Postgres full-text ranking) and a meaning search (local embedding model, pgvector), and the two ranked lists are merged with reciprocal rank fusion.'],
  ['Rerank', 'A cross-encoder model rereads the top 40 merged passages against the question and keeps the best 8. It runs locally on the CPU; no API calls.'],
  ['Answer only from the passages', 'Claude gets the 8 numbered passages and must cite one for every sentence, or say the RHP excerpts don\'t answer it. Citations are then checked: a number that wasn\'t retrieved, or a sentence without one, is flagged.'],
  ['Red flags by area', 'Each of seven risk areas runs its own targeted searches inside the chapters where that risk is disclosed, and Claude returns flags as structured JSON, each tied to the passages behind it.'],
]

export default function Method() {
  const { data } = useFetch(api.evals, [])
  return (
    <main className="mx-auto max-w-[1000px] px-5 py-10">
      <h1 className="font-serif text-[36px] font-semibold tracking-tight">How it works, and how well</h1>
      <ol className="mt-6 space-y-4">
        {STEPS.map(([title, body], i) => (
          <li key={title} className="grid grid-cols-[2rem_minmax(0,1fr)] gap-3">
            <span className="tabular pt-0.5 font-serif text-[18px] text-herring">{i + 1}</span>
            <div>
              <h2 className="font-medium">{title}</h2>
              <p className="max-w-[72ch] text-[14.5px] text-ink-2">{body}</p>
            </div>
          </li>
        ))}
      </ol>

      <h2 className="mt-12 font-serif text-[24px] font-semibold">Evaluation</h2>
      {!data?.available ? (
        <p className="mt-2 text-slate">Evaluation results will appear here after the first eval run.</p>
      ) : (
        <>
          <p className="mt-2 max-w-[72ch] text-[14.5px] text-ink-2">{data.dataset?.description}</p>
          <h3 className="mt-6 font-medium">Retrieval: is the passage with the answer in the top results?</h3>
          <table className="mt-2 w-full border-y border-rule bg-sheet text-[14px]">
            <thead>
              <tr className="text-[13px] text-slate">
                <th className="px-3 py-2 text-left font-normal">Method</th>
                <th className="px-3 py-2 text-right font-normal">Top 1</th>
                <th className="px-3 py-2 text-right font-normal">Top 5</th>
                <th className="px-3 py-2 text-right font-normal">Top 8</th>
                <th className="px-3 py-2 text-right font-normal">MRR</th>
                <th className="px-3 py-2 text-right font-normal">Median time</th>
              </tr>
            </thead>
            <tbody>
              {data.retrieval?.map((r) => (
                <tr key={r.mode} className="tabular border-t border-rule">
                  <td className="px-3 py-2">{r.label}</td>
                  <td className="px-3 py-2 text-right">{pct(r.recall_at_1)}</td>
                  <td className="px-3 py-2 text-right">{pct(r.recall_at_5)}</td>
                  <td className="px-3 py-2 text-right font-medium">{pct(r.recall_at_8)}</td>
                  <td className="px-3 py-2 text-right">{r.mrr.toFixed(3)}</td>
                  <td className="px-3 py-2 text-right">{ms(r.p50_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.answers && data.answers.length > 0 && (
            <>
              <h3 className="mt-6 font-medium">Answers</h3>
              <table className="mt-2 w-full border-y border-rule bg-sheet text-[14px]">
                <thead>
                  <tr className="text-[13px] text-slate">
                    <th className="px-3 py-2 text-left font-normal">Retrieval</th>
                    <th className="px-3 py-2 text-right font-normal">Correct (judged)</th>
                    <th className="px-3 py-2 text-right font-normal">Cites the right page</th>
                    <th className="px-3 py-2 text-right font-normal">Fully cited</th>
                    <th className="px-3 py-2 text-right font-normal">Says "not found" when it should</th>
                    <th className="px-3 py-2 text-right font-normal">Median time</th>
                    <th className="px-3 py-2 text-right font-normal">Cost / answer</th>
                  </tr>
                </thead>
                <tbody>
                  {data.answers.map((r) => (
                    <tr key={r.mode} className="tabular border-t border-rule">
                      <td className="px-3 py-2">{r.label}</td>
                      <td className="px-3 py-2 text-right font-medium">{pct(r.correctness)}</td>
                      <td className="px-3 py-2 text-right">{pct(r.citation_accuracy)}</td>
                      <td className="px-3 py-2 text-right">{pct(r.grounded)}</td>
                      <td className="px-3 py-2 text-right">{pct(r.refusal_accuracy)}</td>
                      <td className="px-3 py-2 text-right">{ms(r.p50_ms)}</td>
                      <td className="px-3 py-2 text-right">${r.cost_per_answer_usd.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
          {data.notes && (
            <ul className="mt-4 list-disc space-y-1 pl-5 text-[13.5px] text-ink-2">
              {data.notes.map((n) => <li key={n}>{n}</li>)}
            </ul>
          )}
        </>
      )}
    </main>
  )
}
