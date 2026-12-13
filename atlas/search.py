import math
from scipy.optimize import brentq


def optimize(p):
    r, t, m = p["radius"], p["target"], p["mass"]

    def residual(f):
        return r * f * f / (2 - f * f) - t

    f, report = brentq(residual, 0, 1.41, full_output=True, xtol=1e-14)
    a = (r + t) / 2
    circular = 2 * math.pi * math.sqrt(m / r)
    return dict(
        speed=f,
        delta=abs(f - 1) * circular * 149597870.7 / (86400 * 365.25),
        days=182.625 * math.sqrt(a**3 / m),
        miss=abs(residual(f)),
        check=abs(f - math.sqrt(2 - r / a)),
        iterations=report.iterations,
    )
