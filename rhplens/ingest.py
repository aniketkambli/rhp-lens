"""Ingest RHP PDFs: parse, chunk, embed, store; then build the issue summary and red-flag report.

    uv run python -m rhplens.ingest                 # every PDF listed in data/raw/sources.csv
    uv run python -m rhplens.ingest carlsberg-india # one document
    uv run python -m rhplens.ingest --no-report     # index only (no API calls)
    uv run python -m rhplens.ingest --report-only   # rebuild reports for indexed documents
"""

from __future__ import annotations

import argparse
import csv
import re
import time

from psycopg.types.json import Jsonb

from . import db
from .config import settings
from .embed import embed_passages
from .parse import parse_pdf


def load_sources() -> list[dict[str, str]]:
    path = settings().data_dir / "raw" / "sources.csv"
    with open(path) as f:
        return [dict(zip(["slug", "pdf_url", "filing_url"], row)) for row in csv.reader(f) if row]


def company_name(slug: str) -> str:
    return " ".join(w.upper() if len(w) <= 3 and w not in ("tech",) else w.capitalize() for w in slug.split("-")) + " Limited"


def index_document(src: dict[str, str]) -> None:
    slug = src["slug"]
    path = settings().data_dir / "raw" / f"{slug}.pdf"
    t0 = time.perf_counter()
    parsed = parse_pdf(path)
    t_parse = time.perf_counter() - t0
    vectors = embed_passages([f"{c.section}\n{c.text}" for c in parsed.chunks])
    t_embed = time.perf_counter() - t0 - t_parse
    sections = [{"name": s.name, "start_page": s.start_page, "end_page": s.end_page} for s in parsed.sections]
    with db.pool().connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM documents WHERE id = %s", [slug])
        cur.execute(
            "INSERT INTO documents (id, company, source_url, filing_url, pages, sections) VALUES (%s,%s,%s,%s,%s,%s)",
            [slug, company_name(slug), src["pdf_url"], src["filing_url"], len(parsed.pages), Jsonb(sections)],
        )
        cur.executemany(
            "INSERT INTO chunks (doc_id, ord, section, page_start, page_end, text, embedding) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            [(slug, c.ord, c.section, c.page_start, c.page_end, c.text, v) for c, v in zip(parsed.chunks, vectors)],
        )
    print(
        f"{slug}: {len(parsed.pages)} pages, {len(sections)} chapters, {len(parsed.chunks)} chunks "
        f"(parse {t_parse:.1f}s, embed {t_embed:.1f}s)"
    )


def report_document(slug: str) -> None:
    import llmlens

    from .redflags import build_report

    t0 = time.perf_counter()
    summary, report = build_report(slug)
    with db.pool().connection() as conn:
        conn.execute(
            "UPDATE documents SET summary = %s, report = %s, company = coalesce(%s, company) WHERE id = %s",
            [Jsonb(summary), Jsonb(report), _company(summary), slug],
        )
    llmlens.flush()
    print(f"{slug}: report {report['counts']} in {time.perf_counter() - t0:.0f}s")


def _company(summary: dict) -> str | None:
    """The summary's company name, unless the model wrote a placeholder instead of a name."""
    name = (summary.get("company") or "").strip()
    if not name or len(name) > 80 or re.search(r"not (stated|found|given)|unknown|passages?", name, re.I):
        return None
    return name


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="*")
    ap.add_argument("--no-report", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--summary-only", action="store_true", help="rebuild only the issue summary")
    args = ap.parse_args()
    db.migrate()
    sources = [s for s in load_sources() if not args.slugs or s["slug"] in args.slugs]
    if args.summary_only:
        from .llm import client
        from .redflags import issue_summary

        client()  # sets up tracing
        for src in sources:
            summary = issue_summary(src["slug"])
            db.rows(
                "UPDATE documents SET summary = %s, company = coalesce(%s, company) WHERE id = %s RETURNING id",
                [Jsonb(summary), _company(summary), src["slug"]],
            )
            print(f"{src['slug']}: {summary.get('business')}")
        return
    for src in sources:
        if not args.report_only:
            index_document(src)
        if not args.no_report:
            report_document(src["slug"])


if __name__ == "__main__":
    main()
