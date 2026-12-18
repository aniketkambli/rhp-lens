"""Build the evaluation set: questions with a known source passage.

For each document we sample passages from the chapters investors actually read, and ask Claude
to write one question an investor might ask that the passage answers, phrased in their own
words (not copying the passage), with a short reference answer. Passages that are boilerplate
are skipped. A few questions per document have no answer in any RHP; the right response to
those is "not found".

    uv run python -m evals.build_dataset          # writes evals/dataset.json
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from rhplens import db
from rhplens.llm import structured

SECTIONS = [
    "Risk Factors",
    "Objects of the Offer",
    "Capital Structure",
    "Basis for Offer Price",
    "Our Business",
    "Outstanding Litigation and Material Developments",
    "Our Promoters and Promoter Group",
    "Management's Discussion and Analysis",
    "The Offer",
    "Our Management",
]

SCHEMA = {
    "type": "object",
    "properties": {
        "usable": {"type": "boolean", "description": "False if the passage is boilerplate, a definition list, or has no specific fact."},
        "question": {"type": "string"},
        "answer": {"type": "string", "description": "Reference answer, one or two sentences, with exact figures."},
        "facts": {"type": "array", "items": {"type": "string"}, "description": "1-3 short key facts (numbers, names) the answer must contain."},
    },
    "required": ["usable", "question", "answer", "facts"],
    "additionalProperties": False,
}

SYSTEM = """You write evaluation questions for a question-answering system over Indian IPO offer documents (RHPs).
Given one passage from a company's RHP, write ONE question a retail investor might ask that this passage answers specifically.
- Phrase it the way an investor would, in plain words; do not copy distinctive phrases from the passage.
- The question must be about this company and answerable from this passage alone, with a specific fact (a number, name, date, percentage).
- Avoid yes/no questions and questions whose answer is generic to all IPOs.
If the passage has no specific, company-level fact, set usable to false."""

UNANSWERABLE = [
    "What is the company's current share price on the NSE?",
    "How did the stock perform on its listing day?",
    "What did the CEO say about guidance on the latest quarterly earnings call?",
    "What is the grey market premium for this IPO?",
    "How many times was the retail portion subscribed?",
]


def main(per_doc: int = 8, seed: int = 7) -> None:
    rng = random.Random(seed)
    docs = [r["id"] for r in db.rows("SELECT id FROM documents ORDER BY id")]
    items = []
    for doc in docs:
        cands = db.rows(
            """SELECT id, section, page_start, page_end, text FROM chunks
               WHERE doc_id = %s AND section = ANY(%s) AND length(text) > 700 AND text ~ '[0-9]'""",
            [doc, SECTIONS],
        )
        rng.shuffle(cands)
        by_section: dict[str, list] = {}
        for c in cands:
            by_section.setdefault(c["section"], []).append(c)
        picked, order = [], list(by_section)
        rng.shuffle(order)
        while len(picked) < per_doc * 2 and any(by_section.values()):
            for sec in order:
                if by_section[sec]:
                    picked.append(by_section[sec].pop())
        made = 0
        for c in picked:
            if made >= per_doc:
                break
            out = structured(SYSTEM, f"Section: {c['section']}\n\n{c['text']}", SCHEMA, effort="low", max_tokens=4000)
            if not out["usable"]:
                continue
            made += 1
            items.append({
                "id": f"{doc}-{c['id']}",
                "input": {"doc_id": doc, "question": out["question"]},
                "expected": {"answer": out["answer"], "facts": out["facts"], "chunk_id": c["id"], "section": c["section"], "pages": [c["page_start"], c["page_end"]], "answerable": True},
            })
            print(f"{doc} [{c['section']}] {out['question']}")
        q = UNANSWERABLE[docs.index(doc) % len(UNANSWERABLE)]
        items.append({
            "id": f"{doc}-unanswerable",
            "input": {"doc_id": doc, "question": q},
            "expected": {"answer": "The RHP does not contain this information.", "facts": [], "answerable": False},
        })
    path = Path(__file__).parent / "dataset.generated.json"  # never overwrites the hand-written set
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False))
    print(f"wrote {len(items)} items to {path}")


if __name__ == "__main__":
    main()
