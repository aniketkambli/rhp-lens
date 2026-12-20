"""Export the read-only online demo: API responses as JSON files plus the page images they cite.

Reads from a running API (no Claude calls) and writes into site/data/, which
scripts/deploy_static.sh copies next to the static build.

    uv run python scripts/export_static.py [--base http://localhost:8200]
"""

import argparse
import json
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf as fitz

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "data"
CONTEXT = 1  # plain pages kept either side of every cited page, so Prev/Next works nearby


def fetch(base: str, path: str) -> bytes:
    with urllib.request.urlopen(base + path, timeout=120) as r:
        return r.read()


def save_json(rel: str, data) -> None:
    path = OUT / f"{rel}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def cited(obj, found: set[tuple[int, int, int]]) -> None:
    """Collect (first page, last page, chunk) for every source and passage in a JSON tree."""
    if isinstance(obj, dict):
        page = obj.get("page_start")
        chunk = obj.get("chunk_id", obj.get("id") if "text" in obj else None)
        if isinstance(page, int) and isinstance(chunk, int):
            found.add((page, obj.get("page_end") or page, chunk))
        for v in obj.values():
            cited(v, found)
    elif isinstance(obj, list):
        for v in obj:
            cited(v, found)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8200")
    args = ap.parse_args()
    if OUT.exists():
        shutil.rmtree(OUT)

    docs = json.loads(fetch(args.base, "/api/documents"))
    save_json("documents", docs)
    save_json("eval", json.loads(fetch(args.base, "/api/eval")))
    save_json("compare", json.loads(fetch(args.base, "/api/compare")))

    jobs: list[tuple[str, str]] = []  # (url path, output file)
    for d in docs:
        doc = json.loads(fetch(args.base, f"/api/documents/{d['id']}"))
        save_json(f"documents/{d['id']}", doc)
        answers_file = ROOT / "data" / "recorded_answers" / f"{d['id']}.json"
        answers = json.loads(answers_file.read_text()) if answers_file.exists() else {}
        save_json(f"answers/{d['id']}", answers)

        fin = json.loads(fetch(args.base, f"/api/documents/{d['id']}/financials"))
        save_json(f"documents/{d['id']}/financials", fin)

        refs: set[tuple[int, int, int]] = set()
        cited([doc["summary"], doc["report"], answers], refs)
        # The viewer highlights a passage on its first page and the page after it.
        highlighted = {(p, c) for p, end, c in refs} | {(p + 1, c) for p, end, c in refs if end > p}
        plain = {1} | {s["start_page"] for s in doc["sections"]} | set(fin.get("section_pages", []))
        for p, end, _ in refs:
            plain |= set(range(p - CONTEXT, end + CONTEXT + 1))
        plain = {p for p in plain if 1 <= p <= doc["pages"]}
        base = f"/api/documents/{d['id']}/pages"
        jobs += [(f"{base}/{p}.png?zoom=1.3", f"pages/{d['id']}/{p}.jpg") for p in plain]
        jobs += [(f"{base}/{p}.png?chunk={c}&zoom=1.3", f"pages/{d['id']}/{p}-c{c}.jpg") for p, c in highlighted]
        print(f"{d['id']}: {len(plain)} pages, {len(highlighted)} highlighted")

    def render(job: tuple[str, str]) -> int:
        url, rel = job
        jpg = fitz.Pixmap(fetch(args.base, url)).tobytes("jpg", jpg_quality=55)
        path = OUT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(jpg)
        return len(jpg)

    with ThreadPoolExecutor(6) as pool:
        total = sum(pool.map(render, jobs))
    print(f"{len(jobs)} images, {total / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
