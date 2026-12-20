import { useState } from 'react'
import { Link } from 'react-router'
import { crore } from '../components/Financials'
import { api, type CompareRow } from '../lib/api'
import { useFetch } from '../lib/useFetch'

type Key = 'company' | 'revenue' | 'growth' | 'profit' | 'margin' | 'equity' | 'high'

const COLUMNS: { key: Key; label: string; numeric: boolean; hint?: string }[] = [
  { key: 'company', label: 'Company', numeric: false },
  { key: 'revenue', label: 'Revenue', numeric: true, hint: 'Latest full fiscal year; total income where revenue is not shown separately' },
  { key: 'growth', label: 'Growth', numeric: true, hint: 'Revenue, latest fiscal year over the one before' },
  { key: 'profit', label: 'Profit after tax', numeric: true },
  { key: 'margin', label: 'Profit margin', numeric: true, hint: 'Profit after tax as a share of revenue' },
  { key: 'equity', label: 'Total equity', numeric: true, hint: 'Latest balance sheet in the RHP' },
  { key: 'high', label: 'High-severity flags', numeric: true },
]

const value = (r: CompareRow, k: Key): number | string | null => (k === 'high' ? (r.counts?.high ?? null) : r[k])
const pct = (v: number | null) => (v == null ? '–' : `${v > 0 ? '+' : ''}${v.toFixed(1)}%`)

export default function Compare() {
  const { data, error } = useFetch(api.compare, [])
  const [sort, setSort] = useState<{ key: Key; desc: boolean }>({ key: 'revenue', desc: true })
  const rows = [...(data ?? [])].sort((a, b) => {
    const x = value(a, sort.key)
    const y = value(b, sort.key)
    if (x == null) return 1 // missing figures always last
    if (y == null) return -1
    const c = typeof x === 'string' ? x.localeCompare(String(y)) : x - (y as number)
    return sort.desc ? -c : c
  })
  const missing = (data ?? []).filter((r) => r.revenue == null)

  return (
    <main className="mx-auto max-w-[1320px] px-5 pb-8">
      <section className="py-8">
        <h1 className="font-serif text-[34px] font-semibold leading-tight tracking-tight">Compare the IPOs</h1>
        <p className="mt-1 max-w-[75ch] text-[15px] text-ink-2">
          The latest full fiscal year for each company, read from the financial tables in its RHP without AI and converted to ₹ crore, next to the
          red flags RHP Lens found. Select a column to sort; each company links to its charts and the pages the numbers came from.
        </p>
      </section>
      {error && <p className="rounded border border-herring/40 bg-white p-4 text-herring">Couldn't load the comparison: {error}</p>}
      {!data && !error && <p className="py-10 text-slate">Loading…</p>}
      {data && (
        <div className="overflow-x-auto border-y border-rule bg-sheet">
          <table className="w-full min-w-[880px] text-[14px]">
            <thead>
              <tr className="text-left text-[13px] text-slate">
                {COLUMNS.map((c) => (
                  <th key={c.key} className={`px-4 py-2.5 font-normal ${c.numeric ? 'text-right' : ''}`} aria-sort={sort.key === c.key ? (sort.desc ? 'descending' : 'ascending') : 'none'}>
                    <button
                      title={c.hint}
                      onClick={() => setSort((s) => ({ key: c.key, desc: s.key === c.key ? !s.desc : c.numeric }))}
                      className={`hover:text-ink ${sort.key === c.key ? 'font-medium text-ink' : ''}`}
                    >
                      {c.label}
                      {sort.key === c.key ? (sort.desc ? ' ↓' : ' ↑') : ''}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-rule align-top">
                  <td className="px-4 py-3">
                    <Link to={`/ipo/${r.id}?tab=financials`} className="font-serif text-[16px] font-semibold hover:underline">{r.company}</Link>
                    <div className="text-[13px] text-slate">{r.sector}</div>
                  </td>
                  <td className="tabular px-4 py-3 text-right">
                    {crore(r.revenue)}
                    {r.fiscal_year && <div className="text-[12px] text-slate">{r.fiscal_year}{r.revenue_label === 'Total income' ? ', total income' : ''}</div>}
                  </td>
                  <td className={`tabular px-4 py-3 text-right ${r.growth != null && r.growth < 0 ? 'text-herring' : ''}`}>{pct(r.growth)}</td>
                  <td className={`tabular px-4 py-3 text-right ${r.profit != null && r.profit < 0 ? 'text-herring' : ''}`}>{crore(r.profit)}</td>
                  <td className="tabular px-4 py-3 text-right">{r.margin == null ? '–' : `${r.margin.toFixed(1)}%`}</td>
                  <td className="tabular px-4 py-3 text-right">
                    {crore(r.equity)}
                    {r.equity_period && <div className="text-[12px] text-slate">{r.equity_period}</div>}
                  </td>
                  <td className="tabular px-4 py-3 text-right">
                    <span className={r.counts?.high ? 'font-semibold text-herring' : 'text-slate'}>{r.counts?.high ?? '–'}</span>
                    {r.counts && <div className="text-[12px] text-slate">{r.counts.medium} medium</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {missing.length > 0 && (
        <p className="mt-3 max-w-[75ch] text-[13px] text-slate">
          No figures for {missing.map((r) => r.company).join(' and ')}: their financial summaries are laid out as text, not tables, so they are left out
          rather than guessed. Their red flags are still on their pages.
        </p>
      )}
    </main>
  )
}
