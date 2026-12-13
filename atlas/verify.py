"""Scalar implementation independent of search matrices and fitted losses."""

import math

OPS = {
    "1": lambda x: 1,
    "x": lambda x: x,
    "x²": lambda x: x**2,
    "x³": lambda x: x**3,
    "√x": math.sqrt,
    "x√x": lambda x: x**1.5,
    "1/√x": lambda x: x**-0.5,
    "1/x": lambda x: x**-1,
    "1/x²": lambda x: x**-2,
    "log(x)": math.log,
    "sin(x)": math.sin,
    "cos(x)": math.cos,
    "exp(−x)": lambda x: math.exp(-x),
}


def predict(candidate, x):
    return math.fsum(
        w * OPS[k](x)
        for k, w in zip(candidate["terms"], candidate["weights"], strict=True)
    )


def verify(c, rows):
    errors = [predict(c, x) - y for x, y in rows]
    score = math.hypot(*errors) / math.hypot(*(y for x, y in rows))
    peak = max(map(abs, errors)) / max(abs(y) for x, y in rows)
    return dict(error=score, peak=peak, passed=score <= 1e-5 and peak <= 1e-4)
