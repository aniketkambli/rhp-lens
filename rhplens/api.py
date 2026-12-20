"""HTTP API and static frontend for RHP Lens."""

from __future__ import annotations

import contextvars
import difflib
import hashlib
import json
import re
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any

import pymupdf as fitz
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db
from .config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.migrate()
    yield


app = FastAPI(title="RHP Lens", version="0.1.0", lifespan=lifespan)

SUGGESTED = [
    "How much of this IPO is an offer for sale, and who is selling?",
    "What will the company do with the money from the fresh issue?",
    "Are there criminal cases against the promoters or directors?",
    "How much revenue comes from the top 10 customers?",
    "What is the P/E at the offer price compared with listed peers?",
    "What were revenue and profit in the latest fiscal year?",
]


# --- documents -------------------------------------------------------------------
@app.get("/api/documents")
def documents() -> list[dict[str, Any]]:
    return db.rows(
        """SELECT id, company, pages, filing_url,
                  summary->>'business' AS business, summary->>'sector' AS sector,
                  summary->>'total_offer_size' AS total_offer_size, summary->>'price_band' AS price_band,
                  report->'counts' AS counts
           FROM documents ORDER BY company"""
    )


@app.get("/api/documents/{doc_id}")
def document(doc_id: str) -> dict[str, Any]:
    found = db.rows("SELECT id, company, pages, source_url, filing_url, sections, summary, report FROM documents WHERE id = %s", [doc_id])
    if not found:
        raise HTTPException(404, "document not found")
    doc = found[0]
    doc["chunks"] = db.rows("SELECT count(*) AS n FROM chunks WHERE doc_id = %s", [doc_id])[0]["n"]
    doc["suggested"] = SUGGESTED
    return doc


@app.get("/api/documents/{doc_id}/financials")
def financials(doc_id: str) -> dict[str, Any]:
    """Figures read from the RHP's restated financial summary tables (rhplens/financials.py)."""
    from .financials import load

    fin = load(doc_id) if re.fullmatch(r"[a-z0-9-]+", doc_id) else None
    return {"available": bool(fin and fin["metrics"]), **(fin or {})}


@app.get("/api/compare")
def compare() -> list[dict[str, Any]]:
    """All IPOs side by side: financials from the tables, offer size and red-flag counts."""
    from .financials import compare_row, load

    return [compare_row(d, load(d["id"])) for d in documents()]


@lru_cache(maxsize=16)
def _pdf(doc_id: str) -> fitz.Document:
    path = settings().data_dir / "raw" / f"{doc_id}.pdf"
    if not path.is_file():
        raise HTTPException(404, "pdf not found")
    return fitz.open(path)


_render_lock = threading.Lock()  # MuPDF documents are not thread-safe


def _norm_word(w: str) -> str:
    return re.sub(r"[^\w₹%]", "", w.lower())


def _chunk_rects(page: fitz.Page, text: str) -> list[fitz.Rect]:
    """Line rectangles covering the chunk's words on this page. The chunk's word sequence is
    aligned with the page's words, so only runs of 4+ consecutive matching words count; a short
    phrase repeated elsewhere on the page is not highlighted."""
    words = page.get_text("words")  # x0, y0, x1, y1, word, block, line, word_no
    page_tokens = [_norm_word(w[4]) for w in words]
    chunk_tokens = [t for t in (_norm_word(w) for w in text.split()) if t]
    sm = difflib.SequenceMatcher(None, page_tokens, chunk_tokens, autojunk=False)
    lines: dict[tuple[int, int], fitz.Rect] = {}
    for a, _, size in sm.get_matching_blocks():
        if size < 4:
            continue
        for w in words[a : a + size]:
            key = (w[5], w[6])
            r = fitz.Rect(w[:4])
            lines[key] = lines[key] | r if key in lines else r
    return list(lines.values())


@app.get("/api/documents/{doc_id}/pages/{page}.png")
def page_image(doc_id: str, page: int, chunk: int | None = None, zoom: float = 1.6) -> Response:
    """Render a page; with ?chunk=<id>, highlight the lines of that chunk found on this page."""
    if not db.rows("SELECT 1 FROM documents WHERE id = %s", [doc_id]):
        raise HTTPException(404, "document not found")
    zoom = max(0.8, min(zoom, 2.5))
    with _render_lock:
        pdf = _pdf(doc_id)
        if not 1 <= page <= pdf.page_count:
            raise HTTPException(404, "page out of range")
        p = pdf[page - 1]
        annots = []
        if chunk is not None:
            rows = db.rows("SELECT text FROM chunks WHERE id = %s AND doc_id = %s", [chunk, doc_id])
            if rows:
                rects = _chunk_rects(p, rows[0]["text"])
                if rects:
                    annots.append(p.add_highlight_annot(rects))
        png = p.get_pixmap(matrix=fitz.Matrix(zoom, zoom), annots=True).tobytes("png")
        for a in annots:
            p.delete_annot(a)
    return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


# --- ask ---------------------------------------------------------------------------
class AskBody(BaseModel):
    doc_id: str
    question: str = Field(min_length=3, max_length=500)


_hits: dict[str, deque[float]] = defaultdict(deque)
_hits_lock = threading.Lock()


def _ip_hash(request: Request) -> str:
    ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")
    return hashlib.sha256(ip.encode()).hexdigest()[:16]


def _check_limits(ip_hash: str) -> None:
    s = settings()
    now = time.time()
    with _hits_lock:
        q = _hits[ip_hash]
        while q and q[0] < now - 3600:
            q.popleft()
        if len(q) >= s.ask_per_ip_per_hour:
            raise HTTPException(429, f"Limit of {s.ask_per_ip_per_hour} questions an hour reached. Try again later.")
        q.append(now)
    spent = db.rows("SELECT coalesce(sum(cost_usd), 0) AS usd FROM usage_log WHERE at > now() - interval '1 day'")[0]["usd"]
    if spent >= s.ask_daily_budget_usd:
        raise HTTPException(429, "The demo's daily budget is used up. The reports and sample answers still work; try asking again tomorrow.")


@app.post("/api/ask")
def ask(body: AskBody, request: Request) -> StreamingResponse:
    if not db.rows("SELECT 1 FROM documents WHERE id = %s", [body.doc_id]):
        raise HTTPException(404, "document not found")
    ip = _ip_hash(request)
    _check_limits(ip)

    from .answer import answer_stream

    def events():
        cost = 0.0
        # Starlette runs each step of a sync generator in a fresh copy of the context, which would
        # cut the model call off from its "ask" trace (and lose its cost). Run every step in one context.
        ctx = contextvars.copy_context()
        gen = answer_stream(body.question.strip(), body.doc_id)
        try:
            while True:
                try:
                    event = ctx.run(next, gen)
                except StopIteration:
                    break
                if event["type"] == "done":
                    cost = event.get("cost_usd") or 0.0
                yield f"data: {json.dumps(event, default=str)}\n\n"
        except Exception as exc:  # surface failures to the UI instead of a dropped stream
            yield f"data: {json.dumps({'type': 'error', 'message': type(exc).__name__ + ': ' + str(exc)[:300]})}\n\n"
        finally:
            db.rows(
                "INSERT INTO usage_log (ip_hash, doc_id, question, cost_usd) VALUES (%s,%s,%s,%s) RETURNING id",
                [ip, body.doc_id, body.question[:500], cost],
            )

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --- evaluation results --------------------------------------------------------------
@app.get("/api/eval")
def eval_results() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[1] / "evals" / "results" / "summary.json"
    if not path.is_file():
        return {"available": False}
    return {"available": True, **json.loads(path.read_text())}


@app.get("/api/health")
def health() -> dict[str, str]:
    db.rows("SELECT 1")
    return {"status": "ok"}


# --- frontend --------------------------------------------------------------------------
web = settings().web_dir
if (web / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        candidate = (web / path).resolve()
        if path and candidate.is_file() and web.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(web / "index.html")
