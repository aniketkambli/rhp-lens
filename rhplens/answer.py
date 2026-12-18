"""Cited answers: retrieve passages, ask Claude to answer only from them, check every citation."""

from __future__ import annotations

import html
import re
from dataclasses import asdict, dataclass, field
from typing import Iterator

import llmlens

from .llm import stream_text
from .retrieve import Mode, Passage, search

SYSTEM = """You answer questions about an Indian IPO offer document (a Red Herring Prospectus, RHP), using only the numbered passages from it that you are given.

Rules:
- Every sentence and every bullet that states a fact from the RHP ends with its source in square brackets, like [2] or [1][4]. That includes the opening sentence that gives the answer, and sentences that add up or compare figures. Cite only passage numbers you were given.
- If the passages do not contain the answer, begin your reply with exactly "I couldn't find this in the retrieved parts of the RHP." and then, if useful, say what the passages do cover. Never fill gaps from general knowledge.
- Keep amounts exactly as the RHP states them, with units (₹ million, ₹ lakh, ₹ crore, %), and say which period or date a figure is for.
- Be direct: lead with the answer in one or two sentences, then add the supporting detail. Use a short bulleted list only for several parallel items. Keep it under 200 words.
- Plain text only, no headings or bold."""

NOT_FOUND = "I couldn't find this in the retrieved parts of the RHP."


@dataclass
class Answer:
    question: str
    answer: str
    passages: list[Passage]
    cited: list[int] = field(default_factory=list)  # 1-based passage numbers used
    invalid_citations: list[int] = field(default_factory=list)
    uncited_sentences: int = 0
    not_found: bool = False

    @property
    def grounded(self) -> bool:
        return not self.invalid_citations and (self.not_found or (self.cited and self.uncited_sentences == 0))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["grounded"] = self.grounded
        d["cited_pages"] = sorted({p for n in self.cited for p in range(self.passages[n - 1].page_start, self.passages[n - 1].page_end + 1)})
        return d


def format_passages(passages: list[Passage]) -> str:
    parts = []
    for i, p in enumerate(passages, 1):
        pages = f"{p.page_start}" if p.page_start == p.page_end else f"{p.page_start}-{p.page_end}"
        parts.append(f'<passage n="{i}" section="{html.escape(p.section)}" pages="{pages}">\n{p.text}\n</passage>')
    return "<passages>\n" + "\n".join(parts) + "\n</passages>"


# A sentence that only says what the passages leave out has nothing to cite.
_GAP = re.compile(
    r"\b(passages?|excerpts?|RHP|document|text)\b[^.]{0,40}\b(does|do|did) not (state|say|mention|specify|give|include|disclose)"
    r"|\bI (couldn't|could not|can't|cannot) (find|verify|confirm|reconcile|tell)"
    r"|\bnot (among|in) the retrieved (passages|parts)",
    re.I,
)
# the model opens with this when the passages don't answer the question at all
_DECLINE = re.compile(r"^\s*I (couldn't|could not) find\b", re.I)


def check_citations(text: str, n_passages: int) -> tuple[list[int], list[int], int]:
    nums = [int(n) for n in re.findall(r"\[(\d+)\]", text)]
    cited = sorted({n for n in nums if 1 <= n <= n_passages})
    invalid = sorted({n for n in nums if not 1 <= n <= n_passages})
    # split on sentence ends, but not after an initial such as "M/s P. Bhayani"
    sentences = [s for s in re.split(r"(?<=[.!?])(?<![\s/.][A-Z]\.)\s+|\n+", text) if len(s.strip()) > 25]
    uncited = sum(1 for s in sentences if not re.search(r"\[\d+\]", s) and NOT_FOUND[:20] not in s and not _GAP.search(s))
    return cited, invalid, uncited


def answer_stream(question: str, doc_id: str, mode: Mode = "hybrid_rerank") -> Iterator[dict]:
    """Yields {"type": "sources"}, then {"type": "delta"} pieces, then {"type": "done"}."""
    with llmlens.span("ask", kind="chain", input={"question": question, "doc_id": doc_id}, mode=mode) as root:
        passages = search(question, doc_id=doc_id, mode=mode)
        yield {"type": "sources", "passages": [asdict(p) for p in passages], "trace_id": root.trace_id}
        if not passages:
            ans = Answer(question, NOT_FOUND, [], not_found=True)
            root.set_output(ans.to_dict())
            yield {"type": "done", "answer": ans.to_dict(), "cost_usd": 0.0}
            return
        prompt = f"{format_passages(passages)}\n\nQuestion: {question}"
        parts: list[str] = []
        with stream_text(SYSTEM, prompt) as stream:
            for text in stream.text_stream:
                parts.append(text)
                yield {"type": "delta", "text": text}
            final = stream.get_final_message()
        text = "".join(parts).strip()
        if final.stop_reason == "refusal":
            text = "The model declined to answer this question."
        cited, invalid, uncited = check_citations(text, len(passages))
        ans = Answer(question, text, passages, cited, invalid, uncited, not_found=bool(_DECLINE.match(text)))
        root.set_output({"answer": text, "cited": cited, "grounded": ans.grounded})
        root.set(grounded=ans.grounded, invalid_citations=invalid)
        cost = sum(s.cost_usd or 0 for s in root.walk())
        yield {"type": "done", "answer": ans.to_dict(), "cost_usd": round(cost, 6)}


def answer(question: str, doc_id: str, mode: Mode = "hybrid_rerank") -> dict:
    """Non-streaming wrapper (used by the eval)."""
    result: dict = {}
    for event in answer_stream(question, doc_id, mode):
        if event["type"] == "done":
            result = event["answer"]
    return result
