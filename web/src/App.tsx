import { STATIC } from './lib/api'
import { Link, NavLink, Route, Routes } from 'react-router'
import Compare from './pages/Compare'
import DocumentPage from './pages/DocumentPage'
import Home from './pages/Home'
import Method from './pages/Method'

export default function App() {
  const nav = ({ isActive }: { isActive: boolean }) => `text-[14px] ${isActive ? 'text-ink' : 'text-slate hover:text-ink'}`
  return (
    <div className="min-h-full">
      <header className="border-b border-rule bg-sheet">
        <div className="mx-auto flex max-w-[1320px] items-center gap-4 px-4 py-3 sm:gap-6 sm:px-5">
          <Link to="/" className="flex shrink-0 items-center gap-2.5">
            <img src="/favicon.svg" alt="" className="size-7" />
            <span className="whitespace-nowrap font-serif text-[19px] font-semibold tracking-tight">RHP Lens</span>
          </Link>
          <nav className="flex gap-4 whitespace-nowrap sm:gap-5">
            <NavLink end to="/" className={nav}>IPOs</NavLink>
            <NavLink to="/compare" className={nav}>Compare</NavLink>
            <NavLink to="/method" className={nav}>How it works</NavLink>
          </nav>
          <a href="https://github.com/aniketkambli/rhp-lens" className="ml-auto hidden text-[14px] text-slate hover:text-ink sm:block">Source code</a>
        </div>
      </header>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/ipo/:id" element={<DocumentPage />} />
        <Route path="/compare" element={<Compare />} />
        <Route path="/method" element={<Method />} />
      </Routes>
      <footer className="mx-auto max-w-[1320px] px-5 py-10 text-[13px] text-slate">
        Built by Aniket Kambli. Offer documents are public filings from sebi.gov.in. This is an analysis tool, not investment advice; check the RHP before you invest.
        {STATIC && ' This online demo is a read-only snapshot of the app, taken on 18 December 2026.'}
      </footer>
    </div>
  )
}
