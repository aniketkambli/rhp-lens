"""The red-flag report: one focused retrieval + one structured Claude call per risk area.

Each area searches only the RHP chapters where that risk is disclosed, runs a few targeted
queries, and asks for flags that cite passage numbers. Citations are resolved back to pages
before the report is stored, so the UI can link every flag to the page it came from.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from typing import Any

import llmlens

from .answer import format_passages
from .llm import structured
from .retrieve import Passage, search

AREAS: list[dict[str, Any]] = [
    {
        "key": "litigation",
        "title": "Litigation and regulatory actions",
        "sections": ["Outstanding Litigation and Material Developments", "Risk Factors"],
        "queries": [
            "criminal proceedings against the company, promoters or directors",
            "outstanding tax proceedings and amount involved",
            "actions by regulatory or statutory authorities SEBI RBI penalties",
            "material civil litigation amount involved",
        ],
        "focus": "pending criminal cases, regulatory actions or penalties, large tax demands, and litigation that is large relative to the company's net worth or profit.",
    },
    {
        "key": "related_party",
        "title": "Related-party dealings",
        "sections": ["Related Party Transactions", "Financial Information", "Risk Factors", "Our Promoters and Promoter Group", "Our Group Companies"],
        "queries": [
            "related party transactions as a percentage of revenue",
            "transactions with promoters, group companies and key managerial personnel",
            "conflict of interest promoter group companies same line of business",
        ],
        "focus": "the size of related-party transactions relative to revenue or expenses, loans or guarantees to promoters or group companies, and group companies in the same line of business.",
    },
    {
        "key": "concentration",
        "title": "Customer, supplier and market concentration",
        "sections": ["Risk Factors", "Our Business", "Management's Discussion and Analysis", "Offer Document Summary"],
        "queries": [
            "top ten customers contribution to revenue from operations",
            "dependence on a limited number of suppliers raw materials",
            "revenue concentrated in a few states, products or geographies",
        ],
        "focus": "how much revenue depends on a few customers, products, suppliers or regions, with the percentages the RHP gives.",
    },
    {
        "key": "financials",
        "title": "Financial health",
        "sections": ["Risk Factors", "Summary Financial Information", "Management's Discussion and Analysis", "Financial Indebtedness", "Capitalisation Statement", "Offer Document Summary"],
        "queries": [
            "net loss or decline in profit after tax",
            "negative cash flows from operating activities",
            "total outstanding borrowings and debt to equity",
            "contingent liabilities not provided for",
            "auditor qualifications or emphasis of matter",
        ],
        "focus": "losses or falling profit, negative operating cash flow, high or rising debt, large contingent liabilities, and any audit qualifications.",
    },
    {
        "key": "offer",
        "title": "Offer structure and use of money",
        "sections": ["The Offer", "Objects of the Offer", "Capital Structure", "Offer Document Summary"],
        "queries": [
            "offer for sale by selling shareholders size versus fresh issue",
            "objects of the fresh issue utilisation of net proceeds",
            "general corporate purposes amount",
            "weighted average cost of acquisition for selling shareholders",
        ],
        "focus": "how much of the offer is an offer for sale (money going to existing shareholders rather than the company), vague or large 'general corporate purposes', and selling shareholders' low cost of acquisition.",
    },
    {
        "key": "valuation",
        "title": "Valuation",
        "sections": ["Basis for Offer Price", "Offer Document Summary", "Capital Structure"],
        "queries": [
            "price earnings ratio at the offer price compared with listed peers",
            "comparison with listed industry peers",
            "price per share of primary and secondary transactions in the last 18 months",
        ],
        "focus": "the P/E or other multiple at the upper price band versus listed peers, and recent share sales or allotments at prices far below the offer price.",
    },
    {
        "key": "governance",
        "title": "Promoters and governance",
        "sections": ["Our Promoters and Promoter Group", "Our Management", "Risk Factors", "Capital Structure", "Other Regulatory and Statutory Disclosures"],
        "queries": [
            "promoter shareholding pledged or encumbered",
            "promoters or directors associated with defaulters or wilful defaulters",
            "past delays in filings, non-compliance with the Companies Act",
            "key managerial personnel attrition or appointed recently",
        ],
        "focus": "pledged promoter shares, links to wilful defaulters or debarred entities, past regulatory non-compliance, and recent changes in key management.",
    },
]

FLAG_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "One or two sentences: the overall picture for this area."},
        "flags": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short headline, under 12 words."},
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "detail": {"type": "string", "description": "What the RHP says, with the figures, in 1-3 sentences."},
                    "passages": {"type": "array", "items": {"type": "integer"}, "description": "Passage numbers that support this flag."},
                },
                "required": ["title", "severity", "detail", "passages"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "flags"],
    "additionalProperties": False,
}

FLAG_SYSTEM = """You are an equity analyst reviewing an Indian IPO offer document (RHP) for risks a retail investor should know about. You work only from the numbered passages you are given.

Return the material red flags for the risk area named in the request.
- Each flag must be supported by the passages you cite. Quote figures exactly, with units and the period.
- Severity: high = could materially hurt the investment (e.g. large losses, criminal cases against promoters, most of the offer going to sellers at a fraction of the price); medium = worth weighing; low = routine disclosure that is still notable.
- Generic boilerplate risks every RHP lists ("we operate in a competitive industry") are not flags unless the passages give company-specific figures.
- If the passages show nothing material, return an empty list and say so in the summary. Do not invent flags.
- Return at most 5 flags, most severe first."""

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "company": {"type": "string"},
        "business": {"type": ["string", "null"], "description": "What the company does, in one plain sentence (products or services and customers). Null only if no passage says."},
        "sector": {"type": "string"},
        "price_band": {"type": ["string", "null"]},
        "total_offer_size": {"type": ["string", "null"]},
        "fresh_issue": {"type": ["string", "null"]},
        "offer_for_sale": {"type": ["string", "null"]},
        "lead_managers": {"type": "array", "items": {"type": "string"}},
        "exchanges": {"type": "array", "items": {"type": "string"}},
        "key_financials": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"label": {"type": "string"}, "value": {"type": "string"}, "period": {"type": "string"}},
                "required": ["label", "value", "period"],
                "additionalProperties": False,
            },
            "description": "Up to 4: revenue from operations, profit after tax, net worth, total borrowings, for the latest full fiscal year.",
        },
        "passages": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["company", "business", "sector", "price_band", "total_offer_size", "fresh_issue", "offer_for_sale", "lead_managers", "exchanges", "key_financials", "passages"],
    "additionalProperties": False,
}

SUMMARY_SYSTEM = """You extract the key facts of an Indian IPO from passages of its offer document (RHP).
Use only the passages. Use null for anything they do not state (RHPs often leave the price band blank until an addendum; then say null). Keep figures and units exactly as written."""


def _gather(doc_id: str, area: dict[str, Any], per_query: int = 5, limit: int = 14) -> list[Passage]:
    seen: dict[int, Passage] = {}
    for q in area["queries"]:
        for p in search(q, doc_id=doc_id, sections=area["sections"], top_k=per_query):
            seen.setdefault(p.id, p)
    if len(seen) < 4:  # the chapter split missed something: widen to the whole document
        for q in area["queries"]:
            for p in search(q, doc_id=doc_id, top_k=per_query):
                seen.setdefault(p.id, p)
    return sorted(seen.values(), key=lambda p: p.score, reverse=True)[:limit]


def _resolve(numbers: list[int], passages: list[Passage]) -> list[dict[str, Any]]:
    out = []
    for n in sorted(set(numbers)):
        if 1 <= n <= len(passages):
            p = passages[n - 1]
            out.append({"chunk_id": p.id, "section": p.section, "page_start": p.page_start, "page_end": p.page_end, "excerpt": p.text[:600]})
    return out


def area_report(doc_id: str, area: dict[str, Any]) -> dict[str, Any]:
    with llmlens.span(f"redflags:{area['key']}", kind="chain", input={"doc_id": doc_id, "area": area["key"]}) as span:
        passages = _gather(doc_id, area)
        user = f"Risk area: {area['title']}. Look for {area['focus']}\n\n{format_passages(passages)}"
        data = structured(FLAG_SYSTEM, user, FLAG_SCHEMA, effort="medium")
        for flag in data["flags"]:
            flag["sources"] = _resolve(flag.pop("passages"), passages)
        result = {"key": area["key"], "title": area["title"], "summary": data["summary"], "flags": data["flags"]}
        span.set_output({"flags": len(data["flags"])})
        return result


def issue_summary(doc_id: str) -> dict[str, Any]:
    with llmlens.span("issue_summary", kind="chain", input={"doc_id": doc_id}):
        area = {
            "sections": ["Cover and Front Matter", "Offer Document Summary", "The Offer", "General Information", "Summary Financial Information", "Our Business"],
            "queries": [
                "price band and minimum bid lot equity shares",
                "offer of equity shares fresh issue aggregating up to offer for sale",
                "book running lead managers registrar to the offer",
                "proposed to be listed on BSE and NSE",
                "revenue from operations profit after tax net worth total borrowings",
                "overview of our business we are engaged in manufacture provide services",
            ],
        }
        passages = _gather(doc_id, area, per_query=4, limit=18)
        data = structured(SUMMARY_SYSTEM, format_passages(passages), SUMMARY_SCHEMA, effort="low")
        data["sources"] = _resolve(data.pop("passages"), passages)
        return data


def build_report(doc_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Returns (issue summary, report). Areas run in parallel."""
    with llmlens.span("build_report", kind="chain", input={"doc_id": doc_id}) as root:
        parent = llmlens.current_span()

        def run(area):
            # threads don't inherit the span context; re-attach so all areas land in one trace
            import contextvars

            from llmlens.core import _current

            ctx = contextvars.copy_context()
            ctx.run(_current.set, parent)
            return ctx.run(area_report, doc_id, area)

        with ThreadPoolExecutor(max_workers=4) as pool:
            areas = list(pool.map(run, AREAS))
        summary = issue_summary(doc_id)
        counts = {s: sum(1 for a in areas for f in a["flags"] if f["severity"] == s) for s in ("high", "medium", "low")}
        report = {"areas": areas, "counts": counts}
        root.set_output(counts)
        return summary, report


def passage_dict(p: Passage) -> dict[str, Any]:
    return asdict(p)
