"""Run the evaluation.

    uv run python -m evals.run_eval retrieval     # no API calls: compares 4 retrieval modes
    uv run python -m evals.run_eval answers       # Claude answers + LLM judge, 2 modes (costs money)

Retrieval hit = a retrieved passage overlaps the source passage's pages in the same document.
Results go to evals/results/ and, when RHP_LENS_ENDPOINT is set, to llm-lens as eval runs.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import llmlens

from evals.check import current as prompt_fingerprint
from rhplens.answer import answer
from rhplens.config import settings
from rhplens.llm import client
from rhplens.retrieve import search

HERE = Path(__file__).parent
RESULTS = HERE / "results"
LABELS = {
    "bm25": "Keyword search only (BM25-style)",
    "vector": "Embedding search only",
    "hybrid": "Hybrid (keyword + embedding, RRF)",
    "hybrid_rerank": "Hybrid + cross-encoder rerank",
}


def load() -> list[dict]:
    return json.loads((HERE / "dataset.json").read_text())


def _init_lens() -> None:
    s = settings()
    llmlens.init(endpoint=s.lens_endpoint, api_key=s.lens_api_key, project="rhp-lens", environment="eval")


def retrieval() -> list[dict]:
    """Each mode is an llmlens eval run (uploaded when RHP_LENS_ENDPOINT is set), so modes can be
    compared item by item in the llm-lens dashboard. Items run one at a time for fair latency."""
    _init_lens()
    items = [i for i in load() if i["expected"]["answerable"]]

    def rank(item, out):
        return next((r for r, p in enumerate(out, 1) if p["page_start"] <= item["expected"]["pages"][1] and p["page_end"] >= item["expected"]["pages"][0]), None)

    def hit_at_1(item, out):
        r = rank(item, out)
        return float(r == 1)

    def hit_at_5(item, out):
        r = rank(item, out)
        return float(bool(r and r <= 5))

    def hit_at_8(item, out):
        return float(rank(item, out) is not None)

    def reciprocal_rank(item, out):
        r = rank(item, out)
        return 1 / r if r else 0.0

    rows = []
    for mode in LABELS:
        def task(item, mode=mode):
            found = search(item["input"]["question"], doc_id=item["input"]["doc_id"], mode=mode, top_k=8)
            return [{"section": p.section, "page_start": p.page_start, "page_end": p.page_end} for p in found]

        run = llmlens.evaluate(
            f"retrieval-{mode}", items, task, [hit_at_1, hit_at_5, hit_at_8, reciprocal_rank],
            config={"mode": mode, "top_k": 8, "label": LABELS[mode]}, dataset_name="rhp-questions-v1", concurrency=1,
        )
        m = run.summary["metrics"]
        row = {
            "mode": mode,
            "label": LABELS[mode],
            "recall_at_1": m["hit_at_1"],
            "recall_at_5": m["hit_at_5"],
            "recall_at_8": m["hit_at_8"],
            "mrr": m["reciprocal_rank"],
            "p50_ms": run.summary.get("latency_p50_ms"),
            "n": run.summary["items"],
        }
        rows.append(row)
        print(json.dumps(row))
    llmlens.flush()
    return rows


def answers(modes=("vector", "hybrid_rerank")) -> list[dict]:
    s = settings()
    llmlens.init(endpoint=s.lens_endpoint, api_key=s.lens_api_key, project="rhp-lens", environment="eval")
    data = load()
    judge = llmlens.scorers.llm_judge(client(), question="input.question", reference="expected.answer", answer="output.answer", model=s.judge_model or s.model)

    def citation_accuracy(item, out):
        if not item["expected"]["answerable"] or not out:
            return None
        cited = [out["passages"][n - 1] for n in out["cited"] if 1 <= n <= len(out["passages"])]
        lo, hi = item["expected"]["pages"]
        return float(any(c["page_start"] <= hi and c["page_end"] >= lo for c in cited))

    def grounded(item, out):
        return float(bool(out and out["grounded"]))

    def refusal(item, out):
        if item["expected"]["answerable"]:
            return None
        return float(bool(out and out["not_found"]))

    rows = []
    for mode in modes:
        run = llmlens.evaluate(
            name=f"answers-{mode}",
            dataset=data,
            task=lambda it, mode=mode: answer(it["input"]["question"], it["input"]["doc_id"], mode=mode),
            scorers=[judge, citation_accuracy, grounded, refusal],
            config={"retrieval": mode, "model": s.model, "effort": s.effort or "low", "top_k": s.top_k, "prompt_sha": prompt_fingerprint()},
            dataset_name=f"rhp-qa-{len(data)}",
            concurrency=4,
        )
        (RESULTS / f"answers-{mode}.json").write_text(json.dumps(run.to_dict(), indent=2, default=str))
        m = run.summary["metrics"]
        rows.append({
            "mode": mode,
            "label": LABELS[mode],
            "correctness": m.get("judge_correctness"),
            "citation_accuracy": m.get("citation_accuracy"),
            "grounded": m.get("grounded"),
            "refusal_accuracy": m.get("refusal"),
            "p50_ms": run.summary.get("latency_p50_ms"),
            "cost_per_answer_usd": round((run.summary.get("cost_usd") or 0) / max(1, len(data)), 5),
            "run_id": run.id,
        })
        print(json.dumps(rows[-1]))
    return rows


def write_summary(**parts) -> None:
    path = RESULTS / "summary.json"
    summary = json.loads(path.read_text()) if path.exists() else {}
    data = load()
    docs = {i["input"]["doc_id"] for i in data}
    summary.update(parts)
    summary["generated_at"] = time.strftime("%Y-%m-%d")
    summary["dataset"] = {
        "questions": len(data),
        "documents": len(docs),
        "unanswerable": sum(1 for i in data if not i["expected"]["answerable"]),
        "description": (
            f"{len(data)} questions over {len(docs)} RHPs filed with SEBI in Nov-Dec 2026. Each answerable question was written "
            "by hand from one randomly sampled passage in the chapters investors read most (paraphrased so it does not reuse the "
            "passage's wording; tables of bare numbers and boilerplate skipped). Each document also has one question no RHP can "
            "answer, such as the listing-day price."
        ),
    }
    summary["notes"] = [
        "A retrieval hit means a retrieved passage overlaps the pages of the passage the question was written from.",
        "Questions come from single passages, which favours keyword search a little; questions that need several chapters are not covered.",
        "Retrieval and reranking run locally on the CPU; cost is Claude tokens only.",
        "The keyword ranking function (ts_rank with length normalisation) was picked by comparing Postgres's options on this same set, so the keyword row is slightly optimistic.",
    ]
    if summary.get("answers"):
        summary["notes"].insert(2, "Correctness is graded by Claude against the reference answer (1, 0.5 or 0); spot-check the run in llm-lens before quoting it.")
    path.write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "retrieval"
    if what == "retrieval":
        write_summary(retrieval=retrieval())
    elif what == "answers":
        write_summary(answers=answers())
