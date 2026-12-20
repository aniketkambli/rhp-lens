"""CI check, no API calls: the saved answer evals must have been run with the prompt in the code.

Each saved run records `prompt_sha`, a fingerprint of the answer prompt it tested. If someone edits
the prompt in rhplens/answer.py without re-running the eval, the fingerprints differ and this fails,
so a prompt change can't be merged on old scores. The eval gate then compares the new scores with
the base branch's.

    uv run python -m evals.check
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parent / "results"


def prompt_sha(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()[:12]


def current() -> str:
    from rhplens.answer import SYSTEM

    return prompt_sha(SYSTEM)


def main() -> int:
    want = current()
    files = sorted(RESULTS.glob("answers-*.json"))
    if not files:
        print("no saved answer runs")
        return 1
    stale = []
    for f in files:
        got = json.loads(f.read_text())["config"].get("prompt_sha")
        print(f"{'ok   ' if got == want else 'STALE'} {f.name}: run prompt {got}, code prompt {want}")
        if got != want:
            stale.append(f.name)
    if stale:
        print("\nThe answer prompt changed since these evals ran. Re-run them and commit the results:\n"
              "    uv run python -m evals.run_eval answers")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
