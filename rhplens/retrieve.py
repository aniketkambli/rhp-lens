"""Retrieval: BM25-style full-text search and vector search in Postgres, fused with
reciprocal rank fusion, then optionally reordered by a cross-encoder.

Every mode is exposed so the eval can compare them on the same questions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from . import db
from .config import settings
from .embed import embed_query, rerank

Mode = Literal["bm25", "vector", "hybrid", "hybrid_rerank"]
RRF_K = 60


@dataclass
class Passage:
    id: int
    doc_id: str
    section: str
    page_start: int
    page_end: int
    text: str
    score: float = 0.0


def _filters(doc_id: str | None, sections: list[str] | None) -> tuple[str, list]:
    where, params = [], []
    if doc_id:
        where.append("doc_id = %s")
        params.append(doc_id)
    if sections:
        where.append("section = ANY(%s)")
        params.append(sections)
    return (" AND " + " AND ".join(where)) if where else "", params


def bm25(query: str, doc_id: str | None, sections: list[str] | None, k: int) -> list[Passage]:
    clause, params = _filters(doc_id, sections)
    # websearch_to_tsquery ANDs every term, which is too strict for natural questions;
    # rewrite it as OR so ranking decides. ts_rank (term frequency, log length normalisation) beat
    # ts_rank_cd here: cover density rewards proximity, which an OR query of common words games.
    found = db.rows(
        f"""
        WITH q AS (SELECT replace(websearch_to_tsquery('english', %s)::text, '&', '|')::tsquery AS tsq)
        SELECT id, doc_id, section, page_start, page_end, text, ts_rank(tsv, q.tsq, 1) AS score
        FROM chunks, q
        WHERE tsv @@ q.tsq {clause}
        ORDER BY score DESC LIMIT %s
        """,
        [query, *params, k],
    )
    return [Passage(**r) for r in found]


def vector(query: str, doc_id: str | None, sections: list[str] | None, k: int) -> list[Passage]:
    clause, params = _filters(doc_id, sections)
    found = db.rows(
        f"""
        SELECT id, doc_id, section, page_start, page_end, text, 1 - (embedding <=> %s) AS score
        FROM chunks WHERE TRUE {clause}
        ORDER BY embedding <=> %s LIMIT %s
        """,
        [embed_query(query), *params, embed_query(query), k],
    )
    return [Passage(**r) for r in found]


def rrf(*ranked: list[Passage]) -> list[Passage]:
    scores: dict[int, float] = {}
    by_id: dict[int, Passage] = {}
    for results in ranked:
        for rank, p in enumerate(results):
            scores[p.id] = scores.get(p.id, 0.0) + 1.0 / (RRF_K + rank + 1)
            by_id[p.id] = p
    fused = sorted(by_id.values(), key=lambda p: scores[p.id], reverse=True)
    for p in fused:
        p.score = round(scores[p.id], 5)
    return fused


def search(
    query: str,
    doc_id: str | None = None,
    sections: list[str] | None = None,
    mode: Mode = "hybrid_rerank",
    top_k: int | None = None,
) -> list[Passage]:
    import llmlens

    s = settings()
    top_k = top_k or s.top_k
    with llmlens.span("retrieve", kind="retrieval", input=query, mode=mode, doc_id=doc_id, sections=sections) as span:
        if mode == "bm25":
            results = bm25(query, doc_id, sections, top_k)
        elif mode == "vector":
            results = vector(query, doc_id, sections, top_k)
        else:
            with llmlens.span("bm25", kind="retrieval"):
                lexical = bm25(query, doc_id, sections, s.candidates)
            with llmlens.span("vector", kind="retrieval"):
                dense = vector(query, doc_id, sections, s.candidates)
            fused = rrf(lexical, dense)
            if mode == "hybrid":
                results = fused[:top_k]
            else:
                pool = fused[: s.candidates]
                with llmlens.span("rerank", kind="retrieval", candidates=len(pool)):
                    scores = rerank(query, [f"{p.section}\n{p.text}" for p in pool]) if pool else []
                for p, sc in zip(pool, scores):
                    p.score = round(float(sc), 4)
                results = sorted(pool, key=lambda p: p.score, reverse=True)[:top_k]
        span.set_output([{"id": p.id, "section": p.section, "pages": [p.page_start, p.page_end], "score": p.score} for p in results])
        return results
