"""MCP server: lets Claude (or any MCP client) research the indexed IPO prospectuses.

No tool here calls a model, so nothing costs money. Search runs the same local hybrid retrieval and
reranking as the app (ONNX on the CPU), so the client's own model can read the passages and answer
with page citations. Needs the app's database (docker compose up -d db) with the RHPs ingested.

    uv run python -m rhplens.mcp_server          # stdio, for Claude Desktop / Claude Code

Claude Code: claude mcp add rhp-lens -- uv run --directory /path/to/rhp-lens python -m rhplens.mcp_server
"""

from __future__ import annotations

import re
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import db

DOC_ID = re.compile(r"^[a-z0-9-]{1,80}$")
AREAS = ("offer", "financials", "litigation", "related_party", "concentration", "governance", "valuation")

server = MCPServer(
    "rhp-lens",
    instructions=(
        "Indian IPO offer documents (SEBI Red Herring Prospectuses). Start with list_ipos for the ids. "
        "Use search_rhp to read passages before stating a fact, and cite their page numbers. Figures in RHPs "
        "are usually in ₹ lakh or ₹ million; keep the unit. Red flags were written by a model from cited "
        "passages: treat them as leads to check, not conclusions."
    ),
)


def _doc(doc_id: str) -> dict[str, Any]:
    if not DOC_ID.match(doc_id):
        raise ToolError("document ids look like appl-containers; call list_ipos")
    found = db.rows("SELECT id, company, pages, filing_url, summary, report FROM documents WHERE id = %s", [doc_id])
    if not found:
        raise ToolError(f"no document {doc_id}; call list_ipos for the ids")
    return found[0]


def _sources(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"section": s.get("section"), "pages": [s.get("page_start"), s.get("page_end")]} for s in sources or []]


@server.tool()
def list_ipos() -> list[dict[str, Any]]:
    """Every indexed IPO: id, company, sector, business, offer size, price band, page count and red-flag counts by severity."""
    return db.rows(
        """SELECT id, company, pages, summary->>'sector' AS sector, summary->>'business' AS business,
                  summary->>'total_offer_size' AS total_offer_size, summary->>'price_band' AS price_band,
                  report->'counts' AS red_flags, filing_url
           FROM documents ORDER BY company"""
    )


@server.tool()
def get_ipo(doc_id: str) -> dict[str, Any]:
    """Key facts of one IPO as extracted from its RHP (offer structure, price band, use of proceeds, promoters...), with the pages they came from."""
    d = _doc(doc_id)
    summary = {k: v for k, v in (d["summary"] or {}).items() if k != "sources"}
    return {
        "id": d["id"], "company": d["company"], "pages": d["pages"], "filing_url": d["filing_url"],
        **summary, "source_pages": _sources((d["summary"] or {}).get("sources", [])),
    }


@server.tool()
def get_red_flags(
    doc_id: str,
    area: Literal["all", "offer", "financials", "litigation", "related_party", "concentration", "governance", "valuation"] = "all",
    min_severity: Literal["low", "medium", "high"] = "low",
) -> list[dict[str, Any]]:
    """Risks a retail investor should know, by area, each with severity, detail and the RHP pages it is based on."""
    rank = {"low": 0, "medium": 1, "high": 2}
    out = []
    for a in (_doc(doc_id)["report"] or {}).get("areas", []):
        if area != "all" and a["key"] != area:
            continue
        flags = [
            {"title": f["title"], "severity": f["severity"], "detail": f["detail"], "sources": _sources(f.get("sources", []))}
            for f in a.get("flags", [])
            if rank.get(f.get("severity"), 0) >= rank[min_severity]
        ]
        if flags or area != "all":
            out.append({"area": a["key"], "title": a.get("title"), "summary": a.get("summary"), "flags": flags})
    return out


@server.tool()
def get_financials(doc_id: str) -> dict[str, Any]:
    """Revenue, total income, profit, net worth and borrowings by period, read from the RHP's restated financial tables (₹ crore), with the source pages."""
    from .financials import load

    _doc(doc_id)
    fin = load(doc_id)
    if not fin or not fin.get("metrics"):
        return {"available": False, "reason": "this RHP prints its financial summary as text the table reader cannot parse"}
    return {"available": True, **fin}


@server.tool()
def compare_ipos() -> list[dict[str, Any]]:
    """All IPOs side by side: latest-year revenue, growth, profit, margin, net worth, offer size and red-flag counts."""
    from .financials import compare_row, load

    docs = db.rows(
        """SELECT id, company, pages, filing_url, summary->>'business' AS business, summary->>'sector' AS sector,
                  summary->>'total_offer_size' AS total_offer_size, summary->>'price_band' AS price_band,
                  report->'counts' AS counts FROM documents ORDER BY company"""
    )
    return [compare_row(d, load(d["id"])) for d in docs]


@server.tool()
def search_rhp(query: str, doc_id: str | None = None, top_k: int = 6) -> list[dict[str, Any]]:
    """Search the RHP text (keyword + embedding search, then a cross-encoder rerank). Returns passages with section and pages. Give doc_id to search one IPO; leave it out to search all."""
    from .retrieve import search

    if doc_id is not None:
        _doc(doc_id)
    top_k = max(1, min(top_k, 12))
    return [
        {"doc_id": p.doc_id, "section": p.section, "pages": [p.page_start, p.page_end], "text": p.text}
        for p in search(query, doc_id=doc_id, top_k=top_k)
    ]


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
