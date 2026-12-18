const STYLE = {
  high: { label: 'High', cls: 'bg-herring text-white' },
  medium: { label: 'Medium', cls: 'bg-[#f6e7cf] text-amber' },
  low: { label: 'Low', cls: 'bg-[#e8ebef] text-slate' },
}

export function Severity({ level }: { level: 'high' | 'medium' | 'low' }) {
  const s = STYLE[level]
  return <span className={`inline-block min-w-[4.2rem] rounded px-2 py-0.5 text-center text-[12px] font-semibold ${s.cls}`}>{s.label}</span>
}

/** Flag counts as a compact strip: the label carries the meaning, colour only repeats it. */
export function CountStrip({ counts }: { counts: { high: number; medium: number; low: number } | null }) {
  if (!counts) return <span className="text-[13px] text-slate">Report not built yet</span>
  return (
    <span className="tabular inline-flex gap-3 text-[13px]">
      <span><b className={counts.high ? 'text-herring' : 'text-slate'}>{counts.high}</b> high</span>
      <span><b className={counts.medium ? 'text-amber' : 'text-slate'}>{counts.medium}</b> medium</span>
      <span><b className="text-slate">{counts.low}</b> low</span>
    </span>
  )
}
