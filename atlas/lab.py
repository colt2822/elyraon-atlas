"""ATLAS experiments use AU, Julian years and solar masses."""

from .orbit import simulate
from .discovery import discover
from .search import optimize

DEFAULT = dict(mass=1, radius=1, speed=1.1, tilt=12, years=1, target=1.524)
LIMITS = dict(
    mass=(0.2, 3),
    radius=(0.5, 3),
    speed=(0.7, 1.35),
    tilt=(-90, 90),
    years=(0.2, 6),
    target=(0.5, 5),
)


def run(options):
    p = DEFAULT.copy()
    for k, v in options.items():
        if (
            k not in LIMITS
            or type(v) not in (int, float)
            or not LIMITS[k][0] <= v <= LIMITS[k][1]
        ):
            raise ValueError(k)
        p[k] = v
    result = simulate(p)
    return dict(
        params=p,
        orbit=result,
        law=discover([row[:7] for row in result["samples"]]),
        search=optimize(p),
        version=1,
    )
