"""Record real answers to each document's suggested questions, for the static online demo.

Calls the running API (one Claude call per question) and stores the server-sent events
in data/recorded_answers/<doc>.json, which the static site replays.

    uv run python scripts/record_answers.py [--base http://localhost:8200] [doc_id ...]
"""

import argparse
import json
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "recorded_answers"


def get(base: str, path: str):
    with urllib.request.urlopen(base + path) as r:
        return json.load(r)


def ask(base: str, doc_id: str, question: str) -> list[dict]:
    req = urllib.request.Request(
        base + "/api/ask",
        data=json.dumps({"doc_id": doc_id, "question": question}).encode(),
        headers={"Content-Type": "application/json"},
    )
    events, buf = [], ""
    with urllib.request.urlopen(req, timeout=60) as r:
        for line in r:
            buf += line.decode()
            while "\n\n" in buf:
                raw, buf = buf.split("\n\n", 1)
                if raw.startswith("data: "):
                    events.append(json.loads(raw[6:]))
    return events


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8200")
    ap.add_argument("docs", nargs="*")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    docs = args.docs or [d["id"] for d in get(args.base, "/api/documents")]
    total = 0.0
    for doc_id in docs:
        doc = get(args.base, f"/api/documents/{doc_id}")
        answers = {}
        for q in doc["suggested"]:
            try:
                events = [e for e in ask(args.base, doc_id, q) if e["type"] != "delta"]
            except TimeoutError:
                events = [e for e in ask(args.base, doc_id, q) if e["type"] != "delta"]
            done = next((e for e in events if e["type"] == "done"), None)
            if not done:
                print(f"  skipped (no answer): {doc_id}: {q} {events[-1] if events else ''}")
                continue
            answers[q] = {"passages": events[0]["passages"], "answer": done["answer"], "cost_usd": done["cost_usd"]}
            total += done["cost_usd"]
            print(f"  {doc_id}: grounded={done['answer']['grounded']} ${done['cost_usd']:.4f}  {q}")
        (OUT / f"{doc_id}.json").write_text(json.dumps(answers, indent=1, ensure_ascii=False))
    print(f"total ${total:.4f}")


if __name__ == "__main__":
    main()
