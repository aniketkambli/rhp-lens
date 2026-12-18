import { useEffect, useState } from 'react'
import { api } from '../lib/api'

export interface Target {
  page: number
  chunk?: number
  label?: string
}

/** The prospectus page itself, with the cited passage highlighted. */
export function Viewer({ docId, pages, target, onClose, sourceUrl }: { docId: string; pages: number; target: Target | null; onClose?: () => void; sourceUrl?: string }) {
  const [page, setPage] = useState(target?.page ?? 1)
  const [loaded, setLoaded] = useState(false)
  const [missing, setMissing] = useState(false)
  useEffect(() => {
    if (target) setPage(target.page)
  }, [target])
  useEffect(() => {
    setLoaded(false)
    setMissing(false)
  }, [page])
  const chunk = target && page >= target.page && page <= target.page + 1 ? target.chunk : undefined
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-rule px-4 py-2.5 text-[13px]">
        <div className="min-w-0 flex-1">
          <div className="font-medium">Page {page} of {pages}</div>
          {target?.label && <div className="truncate text-slate">{target.label}</div>}
        </div>
        <button aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)} className="rounded border border-rule px-2 py-1 disabled:opacity-40 hover:bg-paper">Prev</button>
        <button aria-label="Next page" disabled={page >= pages} onClick={() => setPage(page + 1)} className="rounded border border-rule px-2 py-1 disabled:opacity-40 hover:bg-paper">Next</button>
        {onClose && <button onClick={onClose} className="rounded border border-rule px-2 py-1 hover:bg-paper">Close</button>}
      </div>
      <div className="relative flex-1 overflow-auto bg-[#e9ecf0] p-3">
        {!target ? (
          <p className="m-auto flex h-full max-w-[34ch] items-center justify-center p-8 text-center text-[14px] leading-relaxed text-slate">
            <span>Pick any source chip, like <span className="whitespace-nowrap rounded bg-marker px-1.5 py-0.5 text-ink">p. 42</span>, to open that page here with the passage highlighted.</span>
          </p>
        ) : (
          <>
            {missing && (
              <p className="mx-auto max-w-[36ch] p-8 text-center text-[14px] leading-relaxed text-slate">
                The online demo includes only the pages its answers and red flags cite, and the pages around them. Page {page} is in the{' '}
                {sourceUrl ? <a href={sourceUrl} className="text-ink underline">full RHP on sebi.gov.in</a> : 'full RHP'}.
              </p>
            )}
            {!loaded && !missing && <div className="absolute inset-x-0 top-10 text-center text-[13px] text-slate">Rendering page {page}…</div>}
            <img
              key={`${page}-${chunk}`}
              src={api.pageUrl(docId, page, chunk)}
              alt={`Page ${page} of the RHP`}
              onLoad={() => setLoaded(true)}
              onError={() => setMissing(true)}
              className={`mx-auto w-full max-w-[760px] bg-white shadow-[0_1px_3px_rgba(20,33,61,.18)] transition-opacity ${loaded ? 'opacity-100' : 'opacity-0'} ${missing ? 'hidden' : ''}`}
            />
          </>
        )}
      </div>
    </div>
  )
}

export function SourceChip({ page, section, onOpen, n }: { page: number; section: string; onOpen: () => void; n?: number }) {
  return (
    <button
      onClick={onOpen}
      title={`${section}, page ${page}`}
      className="inline-flex items-center gap-1 rounded bg-marker-soft px-1.5 py-0.5 align-baseline text-[12px] font-medium text-ink hover:bg-marker"
    >
      {n !== undefined && <span className="text-slate">{n}</span>}p. {page}
    </button>
  )
}
