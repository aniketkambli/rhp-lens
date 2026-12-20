import { useState } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { Ask } from '../components/Ask'
import { crore, FinancialsTab } from '../components/Financials'
import { CountStrip, Severity } from '../components/Severity'
import { SourceChip, Viewer, type Target } from '../components/Viewer'
import { api, type Doc, type Financials } from '../lib/api'
import { useFetch } from '../lib/useFetch'

type Tab = 'flags' | 'financials' | 'ask' | 'contents'
const TABS: Tab[] = ['flags', 'financials', 'ask', 'contents']

export default function DocumentPage() {
  const { id = '' } = useParams()
  const { data: doc, error } = useFetch(() => api.document(id), [id])
  const [params] = useSearchParams()
  const [tab, setTab] = useState<Tab>(() => (TABS.find((t) => t === params.get('tab')) ?? 'flags'))
  const [target, setTarget] = useState<Target | null>(null)
  const [drawer, setDrawer] = useState(false)

  if (error) return <main className="mx-auto max-w-[1320px] px-5 py-12 text-herring">Couldn't load this document: {error}</main>
  if (!doc) return <main className="mx-auto max-w-[1320px] px-5 py-12 text-slate">Loading…</main>

  const open = (t: Target) => {
    setTarget(t)
    setDrawer(true)
  }

  return (
    <main className="mx-auto max-w-[1320px] px-5 pb-6">
      <Header doc={doc} open={open} />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,560px)]">
        <div className="min-w-0">
          <div role="tablist" aria-label="Views" className="mb-4 flex gap-6 border-b border-rule">
            {(
              [
                ['flags', 'Red flags'],
                ['financials', 'Financials'],
                ['ask', 'Ask the RHP'],
                ['contents', 'Contents'],
              ] as [Tab, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                role="tab"
                aria-selected={tab === key}
                onClick={() => setTab(key)}
                className={`-mb-px border-b-2 pb-2 text-[15px] ${tab === key ? 'border-ink font-medium text-ink' : 'border-transparent text-slate hover:text-ink'}`}
              >
                {label}
              </button>
            ))}
          </div>
          {tab === 'flags' && <Flags doc={doc} open={open} />}
          {tab === 'financials' && <FinancialsTab docId={doc.id} open={open} />}
          {tab === 'ask' && <Ask doc={doc} open={open} />}
          {tab === 'contents' && <Contents doc={doc} open={open} />}
        </div>
        <aside
          className={`fixed inset-0 z-30 bg-sheet lg:sticky lg:inset-auto lg:top-4 lg:z-auto lg:block lg:h-[calc(100vh-2rem)] lg:rounded lg:border lg:border-rule ${drawer ? 'block' : 'hidden'}`}
          aria-label="Prospectus page"
        >
          <Viewer docId={doc.id} pages={doc.pages} target={target} onClose={() => setDrawer(false)} sourceUrl={doc.source_url} />
        </aside>
      </div>
    </main>
  )
}

/** Latest full-year figures from the financial tables (read without AI), when the table reader found them. */
function tableFacts(fin: Financials | undefined) {
  const m = fin?.available ? fin.metrics : undefined
  if (!m) return null
  const pick = (key: 'revenue' | 'total_income' | 'profit' | 'equity', label: string) => {
    const metric = m[key]
    const p = metric?.points.filter((x) => x.fiscal_year && x.crore != null).sort((a, b) => b.period.localeCompare(a.period))[0]
    return metric && p ? { label: `${label}, ${p.period}`, value: crore(p.crore), page: metric.page } : null
  }
  const facts = [pick('revenue', 'Revenue') ?? pick('total_income', 'Total income'), pick('profit', 'Profit after tax'), pick('equity', 'Net worth')]
  const found = facts.filter((f): f is NonNullable<typeof f> => f !== null)
  return found.length ? found : null
}

function Header({ doc, open }: { doc: Doc; open: (t: Target) => void }) {
  const s = doc.summary
  const { data: fin } = useFetch(() => api.financials(doc.id), [doc.id])
  const fromTables = tableFacts(fin ?? undefined)
  const facts: [string, string | null | undefined][] = [
    ['Price band', s?.price_band],
    ['Total offer', s?.total_offer_size],
    ['Fresh issue', s?.fresh_issue],
    ['Offer for sale', s?.offer_for_sale],
  ]
  return (
    <section className="py-8">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h1 className="font-serif text-[34px] font-semibold leading-tight tracking-tight">{doc.company}</h1>
        {doc.report && <CountStrip counts={doc.report.counts} />}
      </div>
      {s && <p className="mt-1 max-w-[75ch] text-[16px] text-ink-2">{s.business}</p>}
      {s && <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-3 border-y border-rule py-4 md:grid-cols-4">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt className="text-[13px] text-slate">{label}</dt>
            <dd className="tabular text-[15px] font-medium">{value ?? <span className="font-normal text-slate">Not stated</span>}</dd>
          </div>
        ))}
        {fromTables
          ? fromTables.map((f) => (
              <div key={f.label}>
                <dt className="text-[13px] text-slate">{f.label}</dt>
                <dd className="tabular flex items-baseline gap-2 text-[15px] font-medium">
                  {f.value}
                  <SourceChip page={f.page} section="Summary of financial information" onOpen={() => open({ page: f.page, label: 'Summary of financial information' })} />
                </dd>
              </div>
            ))
          : s?.key_financials.map((f) => (
              <div key={f.label}>
                <dt className="text-[13px] text-slate">{f.label}, {f.period}</dt>
                <dd className="tabular text-[15px] font-medium">{f.value}</dd>
              </div>
            ))}
      </dl>}
      <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-slate">
        <span>{doc.pages} pages, {doc.chunks.toLocaleString()} indexed passages</span>
        {s?.lead_managers.length ? <span>Lead managers: {s.lead_managers.join(', ')}</span> : null}
        <a className="underline decoration-rule underline-offset-2 hover:text-ink" href={doc.filing_url}>SEBI filing</a>
        {s?.sources[0] && (
          <span className="inline-flex items-center gap-1.5">
            Source <SourceChip page={s.sources[0].page_start} section={s.sources[0].section} onOpen={() => open({ page: s.sources[0].page_start, chunk: s.sources[0].chunk_id, label: s.sources[0].section })} />
          </span>
        )}
      </p>
    </section>
  )
}

function Flags({ doc, open }: { doc: Doc; open: (t: Target) => void }) {
  if (!doc.report) return <p className="text-slate">The red-flag report for this document hasn't been built yet.</p>
  return (
    <div className="space-y-8">
      {doc.report.areas.map((area) => (
        <section key={area.key} aria-labelledby={`area-${area.key}`}>
          <h2 id={`area-${area.key}`} className="font-serif text-[20px] font-semibold">{area.title}</h2>
          <p className="mt-1 max-w-[75ch] text-[14.5px] text-ink-2">{area.summary}</p>
          {area.flags.length > 0 && (
            <ol className="mt-3 divide-y divide-rule border-y border-rule bg-sheet">
              {area.flags.map((f, i) => (
                <li key={i} className="grid gap-3 px-4 py-3.5 sm:grid-cols-[4.6rem_minmax(0,1fr)]">
                  <div><Severity level={f.severity} /></div>
                  <div>
                    <h3 className="font-medium">{f.title}</h3>
                    <p className="mt-0.5 max-w-[75ch] text-[14.5px] text-ink-2">{f.detail}</p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {f.sources.map((src) => (
                        <SourceChip
                          key={src.chunk_id}
                          page={src.page_start}
                          section={src.section}
                          onOpen={() => open({ page: src.page_start, chunk: src.chunk_id, label: `${src.section}: ${f.title}` })}
                        />
                      ))}
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>
      ))}
    </div>
  )
}

function Contents({ doc, open }: { doc: Doc; open: (t: Target) => void }) {
  return (
    <div>
      <p className="mb-3 max-w-[70ch] text-[14px] text-ink-2">
        The chapters RHP Lens found, from the headings SEBI's disclosure rules require. Search for each red-flag area is limited to the chapters where that risk is disclosed.
      </p>
      <table className="w-full border-y border-rule bg-sheet text-[14px]">
        <thead>
          <tr className="text-left text-[13px] text-slate">
            <th className="px-4 py-2 font-normal">Chapter</th>
            <th className="px-4 py-2 text-right font-normal">Pages</th>
          </tr>
        </thead>
        <tbody>
          {doc.sections.map((s) => (
            <tr key={s.name} className="border-t border-rule">
              <td className="px-4 py-2">
                <button className="text-left hover:underline" onClick={() => open({ page: s.start_page, label: s.name })}>{s.name}</button>
              </td>
              <td className="tabular px-4 py-2 text-right text-slate">
                {s.start_page}–{s.end_page}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
