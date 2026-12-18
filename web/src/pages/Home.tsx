import { Link } from 'react-router'
import { CountStrip } from '../components/Severity'
import { api } from '../lib/api'
import { useFetch } from '../lib/useFetch'

export default function Home() {
  const { data, error } = useFetch(api.documents, [])
  return (
    <main className="mx-auto max-w-[1320px] px-5">
      <section className="mb-10 grid gap-8 border-l-[5px] border-herring py-12 pl-6 md:grid-cols-[1.2fr_1fr] md:items-end md:pl-10">
        <div>
          <h1 className="max-w-[18ch] font-serif text-[40px] font-semibold leading-[1.08] tracking-tight md:text-[52px]">
            The risks in an IPO prospectus, with the page they're on.
          </h1>
        </div>
        <p className="max-w-[52ch] text-[16px] text-ink-2">
          An Indian IPO's offer document (the Red Herring Prospectus) runs to 400 to 600 pages. RHP Lens reads it, lists the red flags in seven areas, and answers your questions.
          Every point links to the exact page, highlighted, so you can check it yourself.
        </p>
      </section>

      <section aria-labelledby="ipos" className="pb-6">
        <div className="mb-3 flex items-baseline justify-between">
          <h2 id="ipos" className="font-serif text-[22px] font-semibold">Recent offer documents</h2>
          <span className="text-[13px] text-slate">Filed with SEBI, Nov–Dec 2026</span>
        </div>
        {error && <p className="rounded border border-herring/40 bg-white p-4 text-herring">Couldn't load the list: {error}</p>}
        {!data && !error && <p className="py-10 text-slate">Loading…</p>}
        {data && data.length === 0 && <p className="py-10 text-slate">No documents indexed yet. Run the ingest script to add some.</p>}
        <ul className="divide-y divide-rule border-y border-rule bg-sheet">
          {data?.map((d) => (
            <li key={d.id}>
              <Link to={`/ipo/${d.id}`} className="grid gap-x-8 gap-y-1 px-4 py-4 hover:bg-[#fbfbfc] md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_auto] md:items-center">
                <div className="min-w-0">
                  <div className="font-serif text-[18px] font-semibold">{d.company}</div>
                  <div className="truncate text-[14px] text-slate">{d.business ?? `${d.pages} pages`}</div>
                </div>
                <div className="text-[14px] text-ink-2">
                  {d.total_offer_size ? <>Offer size {d.total_offer_size}</> : <span className="text-slate">{d.sector ?? ''}</span>}
                </div>
                <CountStrip counts={d.counts} />
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </main>
  )
}
