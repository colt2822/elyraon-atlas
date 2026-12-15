"""Worker protocol: numeric training pairs only."""

import itertools, json, sys
import numpy as np


def rank(rows):
    x, y = np.array(rows, dtype=float).T
    if np.ptp(x) < 1e-9 or np.linalg.norm(y) == 0:
        raise ValueError("uninformative")
    terms = {
        "1": np.ones_like(x),
        "x": x,
        "x²": x * x,
        "x³": x**3,
        "√x": np.sqrt(x),
        "x√x": x * np.sqrt(x),
        "1/√x": 1 / np.sqrt(x),
        "1/x": 1 / x,
        "1/x²": 1 / x**2,
        "log(x)": np.log(x),
        "sin(x)": np.sin(x),
        "cos(x)": np.cos(x),
        "exp(−x)": np.exp(-x),
    }
    scale = {k: np.linalg.norm(v) for k, v in terms.items()}
    out = []
    for n in (1, 2):
        for keys in itertools.combinations(terms, n):
            mat = np.column_stack([terms[k] / scale[k] for k in keys])
            w, _, rk, sv = np.linalg.lstsq(mat, y, rcond=None)
            if rk < n or sv[-1] <= sv[0] * 1e-10:
                continue
            loss = float(np.linalg.norm(mat @ w - y) / np.linalg.norm(y))
            weights = [float(v / scale[k]) for k, v in zip(keys, w)]
            out.append(dict(terms=list(keys), weights=weights, loss=loss))
    # Prefer the simpler form within numerical integration noise.
    return sorted(out, key=lambda r: (round(r["loss"], 7), len(r["terms"]), r["loss"]))


if __name__ == "__main__":
    print(json.dumps(rank(json.load(sys.stdin)), allow_nan=False))
