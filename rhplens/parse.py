"""PDF -> sections -> chunks.

RHPs follow the layout SEBI's ICDR Regulations prescribe, so every document has the same named
chapters ("Risk Factors", "Objects of the Offer", "Outstanding Litigation and Material
Developments", ...). A chapter starts on a new page with its heading in capitals near the top.
We find those starts, assign every page to a chapter, and chunk inside chapters so a passage
never mixes two of them. Each chunk keeps its page range for citations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz

fitz.TOOLS.mupdf_display_errors(False)

# Canonical chapter names, in their usual order, with the variants different issuers use.
CHAPTERS: list[tuple[str, list[str]]] = [
    ("Definitions and Abbreviations", ["DEFINITIONS AND ABBREVIATIONS"]),
    ("Offer Document Summary", ["OFFER DOCUMENT SUMMARY", "SUMMARY OF THE OFFER DOCUMENT", "SUMMARY OF OFFER DOCUMENT"]),
    ("Risk Factors", ["RISK FACTORS"]),
    ("The Offer", ["THE OFFER", "THE ISSUE"]),
    ("Summary Financial Information", ["SUMMARY FINANCIAL INFORMATION", "SUMMARY OF FINANCIAL INFORMATION", "SUMMARY OF RESTATED FINANCIAL INFORMATION"]),
    ("General Information", ["GENERAL INFORMATION"]),
    ("Capital Structure", ["CAPITAL STRUCTURE"]),
    ("Objects of the Offer", ["OBJECTS OF THE OFFER", "OBJECTS OF THE ISSUE"]),
    ("Basis for Offer Price", ["BASIS FOR OFFER PRICE", "BASIS FOR THE OFFER PRICE", "BASIS FOR ISSUE PRICE"]),
    ("Statement of Special Tax Benefits", ["STATEMENT OF SPECIAL TAX BENEFITS", "STATEMENT OF POSSIBLE SPECIAL TAX BENEFITS"]),
    ("Industry Overview", ["INDUSTRY OVERVIEW"]),
    ("Our Business", ["OUR BUSINESS"]),
    ("Key Regulations and Policies", ["KEY REGULATIONS AND POLICIES", "KEY REGULATIONS AND POLICIES IN INDIA"]),
    ("History and Certain Corporate Matters", ["HISTORY AND CERTAIN CORPORATE MATTERS"]),
    ("Our Management", ["OUR MANAGEMENT"]),
    ("Our Promoters and Promoter Group", ["OUR PROMOTERS AND PROMOTER GROUP", "OUR PROMOTER AND PROMOTER GROUP"]),
    ("Our Group Companies", ["OUR GROUP COMPANIES", "GROUP COMPANIES", "OUR GROUP COMPANY"]),
    ("Dividend Policy", ["DIVIDEND POLICY"]),
    ("Financial Information", ["RESTATED CONSOLIDATED FINANCIAL INFORMATION", "RESTATED FINANCIAL INFORMATION", "FINANCIAL INFORMATION", "FINANCIAL STATEMENTS", "RESTATED STANDALONE FINANCIAL INFORMATION"]),
    ("Other Financial Information", ["OTHER FINANCIAL INFORMATION"]),
    ("Related Party Transactions", ["RELATED PARTY TRANSACTIONS", "RESTATED RELATED PARTY TRANSACTIONS", "SUMMARY OF RELATED PARTY TRANSACTIONS"]),
    ("Capitalisation Statement", ["CAPITALISATION STATEMENT", "CAPITALIZATION STATEMENT"]),
    ("Financial Indebtedness", ["FINANCIAL INDEBTEDNESS"]),
    ("Management's Discussion and Analysis", ["MANAGEMENT'S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION AND RESULTS OF OPERATIONS", "MANAGEMENT’S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION AND RESULTS OF OPERATIONS"]),
    ("Outstanding Litigation and Material Developments", ["OUTSTANDING LITIGATION AND MATERIAL DEVELOPMENTS", "OUTSTANDING LITIGATIONS AND MATERIAL DEVELOPMENTS", "OUTSTANDING LITIGATION AND OTHER MATERIAL DEVELOPMENTS"]),
    ("Government and Other Approvals", ["GOVERNMENT AND OTHER APPROVALS"]),
    ("Other Regulatory and Statutory Disclosures", ["OTHER REGULATORY AND STATUTORY DISCLOSURES"]),
    ("Terms of the Offer", ["TERMS OF THE OFFER", "TERMS OF THE ISSUE"]),
    ("Offer Structure", ["OFFER STRUCTURE", "ISSUE STRUCTURE"]),
    ("Offer Procedure", ["OFFER PROCEDURE", "ISSUE PROCEDURE"]),
    ("Restrictions on Foreign Ownership", ["RESTRICTIONS ON FOREIGN OWNERSHIP OF INDIAN SECURITIES"]),
    ("Main Provisions of the Articles of Association", ["MAIN PROVISIONS OF THE ARTICLES OF ASSOCIATION", "DESCRIPTION OF EQUITY SHARES AND TERMS OF THE ARTICLES OF ASSOCIATION"]),
    ("Material Contracts and Documents for Inspection", ["MATERIAL CONTRACTS AND DOCUMENTS FOR INSPECTION"]),
    ("Declaration", ["DECLARATION"]),
]

FRONT = "Cover and Front Matter"


def _norm(line: str) -> str:
    line = line.replace("’", "'").replace("‘", "'")
    line = re.sub(r"[^A-Za-z' ]+", " ", line)
    return re.sub(r"\s+", " ", line).strip().upper()


_LOOKUP = {_norm(v): name for name, variants in CHAPTERS for v in variants}
_ORDER = {name: i for i, (name, _) in enumerate(CHAPTERS)}


@dataclass
class Section:
    name: str
    start_page: int  # 1-based
    end_page: int


@dataclass
class Chunk:
    ord: int
    section: str
    page_start: int
    page_end: int
    text: str


@dataclass
class ParsedDoc:
    path: Path
    pages: list[str]
    sections: list[Section]
    chunks: list[Chunk] = field(default_factory=list)


def _heading_on_page(text: str) -> str | None:
    """A chapter heading among the first few non-empty lines of a page."""
    lines = [l for l in (ln.strip() for ln in text.splitlines()) if l][:8]
    for line in lines:
        norm = re.sub(r"^SECTION [IVXL]+ ", "", _norm(line))  # "SECTION II: RISK FACTORS"
        name = _LOOKUP.get(norm)
        if name:
            return name
    return None


def find_sections(pages: list[str]) -> list[Section]:
    """Chapter starts = the longest run of headings that is increasing in both page number and
    the order SEBI prescribes. That ignores headings quoted on the contents page, cross-references
    and running headers, without trusting any single page."""
    cands: list[tuple[int, str]] = []
    for i, text in enumerate(pages):
        head = text[:400].upper()
        if "TABLE OF CONTENTS" in head:
            continue
        name = _heading_on_page(text)
        if name and not (cands and cands[-1][1] == name and cands[-1][0] == i):  # running header: keep first page
            cands.append((i + 1, name))
    # longest chain with strictly increasing chapter order (pages are already increasing)
    best: list[int] = [1] * len(cands)
    prev: list[int] = [-1] * len(cands)
    for j in range(len(cands)):
        for i in range(j):
            if _ORDER[cands[i][1]] < _ORDER[cands[j][1]] and best[i] + 1 > best[j]:
                best[j], prev[j] = best[i] + 1, i
    starts: list[tuple[int, str]] = []
    if cands:
        k = max(range(len(cands)), key=lambda j: (best[j], -cands[j][0]))
        while k != -1:
            starts.append(cands[k])
            k = prev[k]
        starts.reverse()
    sections: list[Section] = []
    if not starts or starts[0][0] > 1:
        sections.append(Section(FRONT, 1, (starts[0][0] - 1) if starts else len(pages)))
    for j, (page, name) in enumerate(starts):
        end = starts[j + 1][0] - 1 if j + 1 < len(starts) else len(pages)
        sections.append(Section(name, page, end))
    return sections


def _clean(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _blocks(page: fitz.Page) -> list[str]:
    out = []
    for b in page.get_text("blocks", sort=True):
        if b[6] != 0:  # image block
            continue
        t = _clean(b[4])
        if len(t) < 3 or re.fullmatch(r"\d{1,4}", t):  # page numbers
            continue
        out.append(t)
    return out


def chunk_document(doc: fitz.Document, sections: list[Section], target: int = 1400, overlap: int = 200) -> list[Chunk]:
    chunks: list[Chunk] = []
    for sec in sections:
        buf: list[tuple[int, str]] = []
        size = 0

        def flush() -> None:
            nonlocal buf, size
            if not buf:
                return
            text = "\n".join(t for _, t in buf).strip()
            if len(text) > 80:
                chunks.append(Chunk(len(chunks), sec.name, buf[0][0], buf[-1][0], text))
            # keep a tail for overlap so facts split across a boundary are retrievable
            tail, kept = [], 0
            for p, t in reversed(buf):
                if kept + len(t) > overlap:
                    break
                tail.insert(0, (p, t))
                kept += len(t)
            buf, size = tail, kept

        for pno in range(sec.start_page, sec.end_page + 1):
            for block in _blocks(doc[pno - 1]):
                # very long blocks (dense paragraphs, tables) are split on sentence-ish boundaries
                pieces = [block] if len(block) <= target else re.split(r"(?<=[.;:])\s+(?=[A-Z(])", block)
                for piece in pieces:
                    if size + len(piece) > target and size > target * 0.4:
                        flush()
                    buf.append((pno, piece))
                    size += len(piece) + 1
        flush()
    return chunks


def parse_pdf(path: Path) -> ParsedDoc:
    doc = fitz.open(path)
    pages = [doc[i].get_text("text") for i in range(doc.page_count)]
    sections = find_sections(pages)
    parsed = ParsedDoc(path=path, pages=pages, sections=sections)
    parsed.chunks = chunk_document(doc, sections)
    doc.close()
    return parsed
