"""Mission 002. Independent replays of the frozen Mission 13 design."""

import math
from itertools import product
import numpy as np
from scipy.integrate import solve_ivp
from .interstellar import Flight, params, C, GM, SB, START, STARS
from .radiation import radiation
from .rays import rays

ORIGINAL = params(
    dict(speed=4.365173083222335, offset=1.0129121632256204, pitch=40, exponent=10)
)
YEAR = 31557600.0
V = 1e7


def setup(p):
    f = Flight(p)
    mu = GM * STARS[p["star"]][3] / (f.r * V**2)
    return f, mu


def light(p, f, r, u, v, kernel):
    a = math.radians(p["pitch"]) * min(1, 5.01 / r) ** p["exponent"]
    ar, at, q = kernel(
        r, u * V / C, v * V / C, a, f.flux, f.sigma, p["absorption"] * 1e-6
    )
    return ar * f.r / V**2, at * f.r / V**2, q, a


def polar(p, back=None):
    f, mu = setup(p)

    def rhs(t, z):
        r, vr, h = z
        ar, at, _, _ = light(p, f, r, vr, h / r, radiation)
        return vr, h * h / r**3 - mu / r**2 + ar, r * at

    def stop(t, z):
        return z[0] - START if back else z[1]

    stop.terminal = True
    vel = math.sqrt((f.v / V) ** 2 + 2 * mu / START)
    b = p["offset"]
    z = (
        [back, 0, -1.2 * math.sqrt(mu * back)]
        if back
        else [START, -vel * math.sqrt(1 - (b / START) ** 2), -vel * b]
    )
    s = solve_ivp(
        rhs,
        (0, -1200 if back else 1200),
        z,
        rtol=2e-12,
        atol=1e-14,
        events=stop,
        method="DOP853",
        dense_output=True,
    )
    if s.status != 1:
        raise ArithmeticError()
    r, vr, h = s.y[:, -1]
    if back:
        v = math.hypot(vr, h / r)
        return p | dict(
            offset=float(-h / v), speed=math.sqrt(v * v - 2 * mu / START) * V * 100 / C
        )
    return s


def cartesian(p):
    f, mu = setup(p)

    def rhs(t, z):
        x, y, u, v = z
        r = math.hypot(x, y)
        ar, at, _, _ = light(p, f, r, (x * u + y * v) / r, (x * v - y * u) / r, rays)
        ar -= mu / r**2
        return u, v, (x * ar - y * at) / r, (y * ar + x * at) / r

    def turn(t, z):
        return z[0] * z[2] + z[1] * z[3]

    turn.terminal = True
    b = p["offset"]
    s = solve_ivp(
        rhs,
        (0, 1200),
        [
            -math.sqrt(START**2 - b * b),
            b,
            math.sqrt((f.v / V) ** 2 + 2 * mu / START),
            0,
        ],
        rtol=1e-11,
        atol=2e-13,
        events=turn,
    )
    if s.status != 1:
        raise ArithmeticError()
    x, y, u, v = s.y[:, -1]
    r = math.hypot(x, y)
    return r, x * v - y * u


def conic(r, h, mu):
    energy = (h / r) ** 2 / 2 - mu / r
    # Radial velocity is zero at the stow event.
    peri = r if energy >= 0 else min(r, -mu / energy - r)
    return energy, peri


def replay(p, full=False):
    f, mu = setup(p)
    sol = polar(p)
    r, _, h = sol.y[:, -1]
    energy, peri = conic(r, h, mu)
    r2, h2 = cartesian(p)
    e2, peri2 = conic(r2, h2, mu)
    if (
        abs(r - r2) > 1e-6
        or abs(h - h2) > 1e-6
        or abs(peri - peri2) > 1e-5
        or (energy < 0) != (e2 < 0)
    ):
        raise ArithmeticError("Cross-check disagreement")
    duration = sol.t[-1] * f.r / V
    telemetry = []
    for frac in np.linspace(0, 1, 301):
        t = sol.t[-1] * (1 - (1 - frac) ** 3)
        d, u, l = sol.sol(t)
        ar, at, q, a = light(p, f, d, u, l / d, radiation)
        temp = (q / (2 * SB * p["emissivity"])) ** 0.25
        accel = math.hypot(ar, at) * V**2 / f.r
        rate = math.degrees(
            (l / d**2 - (p["exponent"] * a * u / d if d > 5.01 else 0)) * V / f.r
        )
        telemetry.append(
            [
                float(x)
                for x in (
                    (t - sol.t[-1]) * f.r / V,
                    d,
                    math.hypot(u, l / d) * V / 1000,
                    temp,
                    accel,
                    math.degrees(a),
                    rate,
                )
            ]
        )
    peak = max(t[3] for t in telemetry)
    status = (
        "overheat"
        if peak > p["limit"]
        else (
            "impact"
            if peri < 1
            else (
                "clearance"
                if min(peri, peri2) < 5
                else "flyby" if energy >= 0 else "bound"
            )
        )
    )
    period = 2 * math.pi * mu / (-2 * energy) ** 1.5 if energy < 0 else None
    closure = None
    if period and status == "bound":

        def coast(t, z):
            x, y, u, v = z
            k = -mu / math.hypot(x, y) ** 3
            return u, v, k * x, k * y

        orbit = solve_ivp(
            coast,
            (0, period),
            [r, 0, 0, h / r],
            rtol=1e-11,
            atol=1e-13,
            t_eval=[period / 2, period],
            method="DOP853",
        )
        if not orbit.success:
            raise ArithmeticError()
        closure = math.dist(orbit.y[:2, -1], [r, 0]) * f.r
        if (
            closure > max(100.0, r * f.r * 1e-7)
            or abs(min(r, math.hypot(*orbit.y[:2, 0])) - peri) > 1e-6
        ):
            raise ArithmeticError("Orbit closure")
    year = f.distance * 100 / p["speed"] + duration / YEAR
    return dict(
        params=p,
        status=status,
        years=year,
        stow=r,
        closest=peri,
        peak=peak,
        periodDays=period * f.r / V / 86400 if period else None,
        exit=math.sqrt(2 * energy) * V / 1000 if energy >= 0 else None,
        peakAcceleration=max(t[4] for t in telemetry),
        peakRate=max(abs(t[6]) for t in telemetry),
        closure=closure,
        stowDelta=abs(r - r2),
        energy=energy * V**2,
        path=telemetry if full else [],
    )


def delay_test(p, seconds, state=None):
    """Hold illumination after radial turn for a finite command delay."""
    f, mu = setup(p)
    r, u, h = polar(p).y[:, -1] if state is None else state

    def rhs(t, state):
        d, v, l = state
        ar, at, _, _ = light(p, f, d, v, l / d, radiation)
        return v, l * l / d**3 - mu / d**2 + ar, d * at

    s = solve_ivp(
        rhs, (0, seconds * V / f.r), [r, u, h], rtol=1e-11, atol=1e-13, method="DOP853"
    )
    if not s.success:
        raise ArithmeticError()
    d, v, l = s.y[:, -1]
    energy = (v * v + (l / d) ** 2) / 2 - mu / d
    e = math.sqrt(max(0, 1 + 2 * energy * (l / mu) ** 2))
    closest = min(r, l * l / (mu * (1 + e))) if energy < 0 else r
    return dict(
        seconds=seconds,
        closest=closest,
        energy=energy * V * V,
        status=(
            "flyby"
            if energy >= 0
            else "impact" if closest < 1 else "clearance" if closest < 5 else "bound"
        ),
    )


def motion(years):
    # Akeson et al. 2021 tables 8–9, AB barycenter. Linear drift only.
    vt = 4.74047 * math.hypot(3639.95, 700.40) / 750.81
    au = 149597870.7
    return dict(
        transverseKms=vt,
        transverseAU=vt * years * YEAR / au,
        radialAU=-22.3796 * years * YEAR / au,
    )


TARGETS = (5.01, 5.05, 5.1, 5.15, 5.2, 5.25, 5.3)


def variants(p):
    for b, v, t in product((-1, 0, 1), repeat=3):
        yield p | dict(
            offset=p["offset"] + 0.001 * b,
            speed=p["speed"] + 0.001 * v,
            pitch=p["pitch"] + 0.1 * t,
        )


def combined(p):
    # Polar screen only. Preserve even failed grid points.
    cases = []
    for q in variants(p):
        s = polar(q)
        f, _ = setup(q)
        years = f.distance * 100 / q["speed"] + s.t[-1] * f.r / V / YEAR
        outcomes = []
        for delay in (1, 2):
            test = delay_test(q, delay, s.y[:, -1])
            test["passed"] = test["status"] == "bound" and bool(
                years + delay / YEAR < 100
            )
            outcomes.append(test)
        cases.append(dict(params=q, outcomes=outcomes))
    return dict(
        cases=cases,
        counts=[sum(row["outcomes"][i]["passed"] for row in cases) for i in (0, 1)],
    )


def campaign(target=5.01, update=lambda *args: None):
    if target not in TARGETS:
        raise ValueError("Invalid stow radius")
    checks = force_checks()
    if checks["worst"] > 1e-10:
        raise ArithmeticError("Force check")
    update("Replay original approach", 0)
    original = replay(ORIGINAL, True)
    sweep = []
    for idx, d in enumerate(TARGETS):
        update("Targeting stow radii", idx + 1)
        result = replay(polar(ORIGINAL, d))
        result["delayTwo"] = delay_test(result["params"], 2)
        result["combined"] = combined(result["params"])
        sweep.append(result)
    # Keep the targets fixed across repeats, including runs that fail.
    selected = sweep[TARGETS.index(target)]["params"]
    tuned = replay(selected, True)
    grid = []
    for i, q in enumerate(variants(selected)):
        update("Navigation and pitch", 8 + i)
        grid.append(replay(q))
    delays = []
    for i, dt in enumerate((0.01, 0.1, 0.5, 1, 2, 5, 10, 30)):
        update("Stow timing", 35 + i)
        delays.append(delay_test(selected, dt))
    materials = []
    for i, (key, value) in enumerate(
        [
            ("density", 0.85 * 0.99),
            ("density", 0.85 * 1.01),
            ("absorption", 10),
            ("absorption", 500),
            ("absorption", 1000),
            ("absorption", 2000),
            ("emissivity", 0.2),
        ]
    ):
        update("Sail tolerances", 43 + i)
        case = replay(selected | {key: value})
        case.update(field=key, value=value)
        materials.append(case)
    update("Complete", 50)
    return dict(
        version=5,
        checks=checks,
        target=target,
        original=original,
        tuned=tuned,
        sweep=sweep,
        grid=grid,
        delays=delays,
        materials=materials,
        motion=motion(tuned["years"]),
    )


def force_checks():
    # Independent parameter combinations include stress points well outside
    # the flight's speed envelope. Scale vector differences by vector norms.
    worst = 0
    count = 0
    f = Flight(ORIGINAL)
    for d, br, bt, theta, alpha in product(
        (5.01, 9, 500),
        (-0.99, -0.2, -0.044, 0, 0.01),
        (-0.03, 0, 0.03),
        (-0.55, 0, 0.7),
        (0, 0.0001, 1),
    ):
        args = (d, br, bt, theta, f.flux, f.sigma, alpha)
        a, b = radiation(*args), rays(*args)
        worst = max(
            worst,
            math.dist(a[:2], b[:2]) / math.hypot(*a[:2]),
            abs(a[2] - b[2]) / max(1, a[2]),
        )
        count += 1
    return dict(count=count, worst=worst)
