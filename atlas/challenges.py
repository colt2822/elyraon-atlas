"""Data generation. Keep seeds, labels and evaluation points out of the worker."""

import random, math
from .orbit import simulate


def gravity(speed):
    rows = simulate(dict(mass=1, radius=1, tilt=17, speed=speed, years=0.55))["samples"]
    result = []
    for i in range(6, 718, 12):
        v = rows[i - 2 : i + 3]
        accel = [
            (v[0][j] - 8 * v[1][j] + 8 * v[3][j] - v[4][j]) / (12 * rows[1][0])
            for j in (4, 5, 6)
        ]
        result.append([math.hypot(*rows[i][1:4]), math.hypot(*accel)])
    return result


def period(x):
    # Measure the first upward crossing after launch, in years.
    from scipy.integrate import solve_ivp

    def cross(t, s):
        return s[1]

    cross.direction = 1
    cross.terminal = 2

    def rhs(t, s):
        a, b, u, v = s
        k = -4 * math.pi**2 / math.hypot(a, b) ** 3
        return [u, v, k * a, k * b]

    sol = solve_ivp(
        rhs,
        (0, 9),
        [x, 0, 0, 2 * math.pi / math.sqrt(x)],
        events=cross,
        method="DOP853",
        atol=1e-12,
        rtol=1e-10,
    )
    return float(sol.t_events[0][1])


def generate(kind, seed):
    rng = random.Random(seed)
    if kind == "gravity":
        return gravity(1.13), gravity(0.91)
    a, b = rng.uniform(0.5, 4), rng.uniform(0.5, 4)
    mode = rng.randrange(4)

    def target(x):
        if kind == "period":
            return period(x)
        if kind == "escape":
            return math.sqrt(8 * math.pi**2 / x)
        if kind == "control":
            return math.sin(9 * x) + 0.3 * math.cos(15 * x)
        if kind == "noise":
            return rng.gauss(0, 1)
        if kind != "hidden":
            raise ValueError()
        return (
            a * x * x - b * math.log(x),
            a / x + b * math.sin(x),
            a * math.exp(-x) - b * x**3,
            a + b * math.sqrt(x),
        )[mode]

    train = [rng.uniform(0.8, 2.2) for _ in range(32)]
    test = [rng.uniform(0.42, 0.75) for _ in range(10)] + [
        rng.uniform(2.3, 3.6) for _ in range(10)
    ]
    return [[x, target(x)] for x in sorted(train)], [
        [x, target(x)] for x in sorted(test)
    ]
