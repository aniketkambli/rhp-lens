import { api, type FinMetric, type FinPoint, type Financials as Fin } from '../lib/api'
import { useFetch } from '../lib/useFetch'
import type { Target } from './Viewer'

export const crore = (v: number | null | undefined, digits = 1) =>
  v == null ? '–' : `₹${v.toLocaleString('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: digits })} cr`

/** Oldest first, so a chart reads left to right in time. Part-year periods go last. */
function ordered(points: FinPoint[]): FinPoint[] {
  const full = points.filter((p) => p.fiscal_year).sort((a, b) => a.period.localeCompare(b.period))
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
  const when = (p: FinPoint) => { const [m, y] = p.period.split(' '); return Number(y) * 12 + MONTHS.indexOf(m) }
  const part = points.filter((p) => !p.fiscal_year).sort((a, b) => when(a) - when(b))
  return [...full, ...part]
}

/** One metric as columns: full fiscal years solid, a part-year period outlined (not comparable). */
function Chart({ metric, onOpen }: { metric: FinMetric; onOpen: () => void }) {
  const pts = ordered(metric.points)
  const vals = pts.map((p) => p.crore ?? 0)
  const max = Math.max(0, ...vals)
  const min = Math.min(0, ...vals)
  const W = 280
  const H = 160
  const top = 22
  const bottom = 34
  const plot = H - top - bottom
  const span = max - min || 1
  const y = (v: number) => top + ((max - v) / span) * plot
  const slot = W / pts.length
  const bw = Math.min(46, slot * 0.56)
  return (
    <figure className="rounded border border-rule bg-sheet p-4">
      <figcaption className="flex items-baseline justify-between gap-2">
        <span className="font-medium">{metric.name}</span>
        <button onClick={onOpen} className="tabular shrink-0 whitespace-nowrap rounded bg-marker-soft px-1.5 py-0.5 text-[12px] hover:bg-marker" title={`“${metric.label_in_rhp}”, in ₹ ${metric.unit_in_rhp}s in the RHP`}>
          p. {metric.page}
        </button>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="mt-2 w-full" role="img" aria-label={`${metric.name}: ${pts.map((p) => `${p.period} ${crore(p.crore)}`).join(', ')}`}>
        <line x1={0} x2={W} y1={y(0)} y2={y(0)} stroke="var(--color-rule)" />
        {pts.map((p, i) => {
          const v = p.crore ?? 0
          const x = i * slot + (slot - bw) / 2
          const y0 = y(Math.max(v, 0))
          const h = Math.max(1, Math.abs(y(v) - y(0)))
          const neg = v < 0
          const label = p.crore == null ? 'n/a' : p.crore.toLocaleString('en-IN', { maximumFractionDigits: 0 })
          return (
            <g key={p.period}>
              <title>{`${p.period}${p.fiscal_year ? '' : ' (part year)'}: ${crore(p.crore)}`}</title>
              <rect
                x={x}
                y={y0}
                width={bw}
                height={h}
                rx={3}
                fill={p.fiscal_year ? (neg ? 'var(--color-herring)' : 'var(--color-ink)') : 'var(--color-sheet)'}
                stroke={p.fiscal_year ? 'none' : neg ? 'var(--color-herring)' : 'var(--color-ink)'}
                strokeDasharray={p.fiscal_year ? undefined : '3 2'}
              />
              <text x={x + bw / 2} y={neg ? y(0) - 6 : y0 - 6} textAnchor="middle" className="tabular" fontSize="12.5" fill={neg ? 'var(--color-herring)' : 'var(--color-ink)'}>
                {label}
              </text>
              <text x={x + bw / 2} y={H - bottom + 18} textAnchor="middle" fontSize="12" fill="var(--color-slate)">
                {p.period}
              </text>
              {!p.fiscal_year && (
                <text x={x + bw / 2} y={H - bottom + 31} textAnchor="middle" fontSize="10.5" fill="var(--color-slate)">
                  part year
                </text>
              )}
            </g>
          )
        })}
      </svg>
    </figure>
  )
}

export function FinancialsTab({ docId, open }: { docId: string; open: (t: Target) => void }) {
  const { data } = useFetch(() => api.financials(docId), [docId])
  if (!data) return <p className="text-slate">Loading…</p>
  return <FinancialsView fin={data} open={open} />
}

function FinancialsView({ fin, open }: { fin: Fin; open: (t: Target) => void }) {
  const m = fin.metrics ?? {}
  const top = m.revenue ?? m.total_income
  const charts = [top, m.profit, m.equity, m.borrowings].filter((x): x is FinMetric => !!x)
  const section = fin.section_pages?.[0]
  if (!fin.available || !charts.length)
    return (
      <div className="max-w-[70ch] space-y-2 text-[14.5px] text-ink-2">
        <p>The financial summary in this RHP is laid out as text rather than a table, so RHP Lens doesn't chart it, rather than risk misreading the numbers.</p>
        {section && (
          <button onClick={() => open({ page: section, label: 'Summary of restated financial information' })} className="underline decoration-rule underline-offset-2 hover:text-ink">
            Open the financial summary on page {section}
          </button>
        )}
      </div>
    )
  const periods = ordered(charts[0].points)
  return (
    <div className="space-y-5">
      <p className="max-w-[75ch] text-[14px] text-ink-2">
        Read straight from the tables in the RHP's summary of restated financial information, with no AI involved, and converted to ₹ crore. Each
        number is kept only if it passes consistency checks (revenue no larger than total income, profit no larger than income). Select a page number
        to see the table it came from.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        {charts.map((c) => (
          <Chart key={c.name} metric={c} onOpen={() => open({ page: c.page, label: `${c.label_in_rhp} (₹ ${c.unit_in_rhp}s in the RHP)` })} />
        ))}
      </div>
      <table className="w-full border-y border-rule bg-sheet text-[14px]">
        <caption className="sr-only">The same figures as a table</caption>
        <thead>
          <tr className="text-left text-[13px] text-slate">
            <th className="px-4 py-2 font-normal">₹ crore</th>
            {periods.map((p) => (
              <th key={p.period} className="px-4 py-2 text-right font-normal">
                {p.period}
                {!p.fiscal_year && <span className="block text-[11.5px]">part year</span>}
              </th>
            ))}
            <th className="px-4 py-2 text-right font-normal">Source</th>
          </tr>
        </thead>
        <tbody>
          {charts.map((c) => (
            <tr key={c.name} className="border-t border-rule">
              <td className="px-4 py-2">{c.name}</td>
              {periods.map((p) => (
                <td key={p.period} className={`tabular px-4 py-2 text-right ${(c.points.find((q) => q.period === p.period)?.crore ?? 0) < 0 ? 'text-herring' : ''}`}>
                  {crore(c.points.find((q) => q.period === p.period)?.crore, 2).replace('₹', '').replace(' cr', '')}
                </td>
              ))}
              <td className="px-4 py-2 text-right">
                <button onClick={() => open({ page: c.page, label: c.label_in_rhp })} className="tabular text-[13px] underline decoration-rule underline-offset-2 hover:text-ink">
                  p. {c.page}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {fin.rejected && Object.keys(fin.rejected).length > 0 && (
        <p className="text-[13px] text-slate">Left out after failing a check: {Object.entries(fin.rejected).map(([k, why]) => `${k} (${why})`).join('; ')}.</p>
      )}
    </div>
  )
}
