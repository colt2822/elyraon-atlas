"""Fixed-seed, local-only regression checks for the search and verifier."""

from collections import Counter
import json
from .challenges import generate
from .symbolic import rank
from .verify import verify


def benchmark():
    report = {}
    for kind in ("hidden", "noise", "control"):
        counts = Counter()
        for seed in range(100):
            train, test = generate(kind, seed)
            winner = rank(train)[0]
            verdict = verify(winner, test)
            counts["passed" if verdict["passed"] else "rejected"] += 1
        report[kind] = dict(counts)
    return report


if __name__ == "__main__":
    result = benchmark()
    print(json.dumps(result, indent=2))
    if any(
        result[k].get("passed" if k == "hidden" else "rejected") != 100 for k in result
    ):
        raise SystemExit(1)
