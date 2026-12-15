"""Mission 002. Independent replays of the frozen Mission 13 design."""

import math
from itertools import product
import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import brentq, minimize_scalar
from .interstellar import Flight, params, C, GM, SB, START, STARS
from .radiation import radiation
from .rays import rays

ORIGINAL = params(
    dict(speed=4.365173083222335, offset=1.0129121632256204, pitch=40, exponent=10)
)
YEAR = 31557600.0
V = 1e7
AU = 149597870.7
LY_PER_PC = 3.261563777
KINK = 5.01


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


def _temperature(p, f, r, u, v):
    """Sail temperature at one dense-output state, in kelvin.

    Radiation is only defined outside the stellar disk.  Invalid states return
    NaN so the extrema scan can ignore them; the status still reports contact
    from the tracked radius.
    """
    if not all(map(math.isfinite, (r, u, v))) or r < 2:
        return float("nan")
    try:
        _, _, q, _ = light(p, f, r, u, v, radiation)
    except ValueError:
        return float("nan")
    return max(0.0, q / (2 * SB * p["emissivity"])) ** 0.25


def _temperature_at(p, f, sol, t):
    r, u, l = sol.sol(t)
    return _temperature(p, f, r, u, l / r)


def _kink_times(p, sol, t0, t1, samples=65):
    """Times where the capped steering angle changes branch, r = 5.01 R."""
    if not p["exponent"] or t1 <= t0:
        return []
    ts = np.linspace(t0, t1, samples)
    values = [sol.sol(t)[0] - KINK for t in ts]
    out = []
    for a, b, fa, fb in zip(ts[:-1], ts[1:], values[:-1], values[1:]):
        if fa == 0:
            out.append(float(a))
        elif fa * fb < 0:
            try:
                out.append(
                    float(
                        brentq(
                            lambda x: sol.sol(x)[0] - KINK,
                            a,
                            b,
                            xtol=1e-12,
                            rtol=1e-14,
                        )
                    )
                )
            except (ValueError, RuntimeError):
                pass
    if abs(values[-1]) < 1e-10:
        out.append(float(t1))
    return sorted(set(out))


def _refine(fun, lo, hi, maximize, tol):
    if not hi > lo:
        return None
    sign = -1.0 if maximize else 1.0
    try:
        result = minimize_scalar(
            lambda x: sign * fun(x),
            bounds=(lo, hi),
            method="bounded",
            options={"xatol": tol, "maxiter": 100},
        )
    except (ValueError, RuntimeError):
        return None
    if not result.success or not math.isfinite(result.fun):
        return None
    return float(result.x), sign * float(result.fun)


def _path_extremes(p, f, sol, t0, t1, samples=161):
    """Continuous temperature and radius extrema on [t0, t1].

    Each smooth interval between steering-law kinks is scanned using both a
    fixed grid and the solver's own accepted-step knots.  The knots matter:
    near an endpoint a physical peak can be much narrower than the fixed grid,
    while the dense-output knots already resolve it.  Every bracketed local
    extremum is refined with bounded scalar minimisation, and both boundary
    intervals of every smooth segment are refined explicitly so an extremum
    adjacent to a segment edge is not lost.
    """
    if t1 <= t0:
        raise ArithmeticError("empty path interval")
    edges = [t0] + [t for t in _kink_times(p, sol, t0, t1) if t0 < t < t1] + [t1]
    out = dict(
        maxTemp=-math.inf,
        maxTime=t0,
        minTemp=math.inf,
        minTime=t0,
        minRadius=math.inf,
        minRadiusTime=t0,
    )
    tol = 1e-9 * max(1.0, abs(t1 - t0))
    knots = np.asarray(getattr(sol, "t", ()), dtype=float)
    knots = knots[np.isfinite(knots)]

    def temperature(t):
        return _temperature_at(p, f, sol, t)

    def radius(t):
        return float(sol.sol(t)[0])

    def record(t, temp, rad):
        if math.isfinite(temp):
            if temp > out["maxTemp"]:
                out["maxTemp"], out["maxTime"] = temp, float(t)
            if temp < out["minTemp"]:
                out["minTemp"], out["minTime"] = temp, float(t)
        if math.isfinite(rad) and rad < out["minRadius"]:
            out["minRadius"], out["minRadiusTime"] = rad, float(t)

    def refine_interval(lo, hi):
        for maximize in (True, False):
            refined = _refine(temperature, lo, hi, maximize, tol)
            if refined:
                record(refined[0], refined[1], radius(refined[0]))
        refined = _refine(radius, lo, hi, False, tol)
        if refined:
            record(refined[0], temperature(refined[0]), refined[1])

    for a, b in zip(edges[:-1], edges[1:]):
        if b <= a:
            continue
        ts = np.linspace(a, b, samples)
        inside = knots[(knots >= a) & (knots <= b)]
        ts = np.unique(np.concatenate((ts, inside)))
        temps = [temperature(t) for t in ts]
        radii = [radius(t) for t in ts]
        for t, temp, rad in zip(ts, temps, radii):
            record(t, temp, rad)
        for i in range(1, len(ts) - 1):
            left, mid, right = temps[i - 1 : i + 2]
            if not all(map(math.isfinite, (left, mid, right))):
                continue
            if mid >= left and mid >= right:
                refined = _refine(temperature, ts[i - 1], ts[i + 1], True, tol)
                if refined:
                    record(refined[0], refined[1], radius(refined[0]))
            if mid <= left and mid <= right:
                refined = _refine(temperature, ts[i - 1], ts[i + 1], False, tol)
                if refined:
                    record(refined[0], refined[1], radius(refined[0]))
            rl, rm, rr = radii[i - 1 : i + 2]
            if rm <= rl and rm <= rr:
                refined = _refine(radius, ts[i - 1], ts[i + 1], False, tol)
                if refined:
                    record(refined[0], temperature(refined[0]), refined[1])
        if len(ts) > 1:
            refine_interval(ts[0], ts[1])
        if len(ts) > 2:
            refine_interval(ts[-2], ts[-1])
    if not all(
        math.isfinite(out[k])
        for k in ("maxTemp", "minTemp", "minRadius")
    ):
        raise ArithmeticError("No finite path extrema")
    return out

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
    extremes = _path_extremes(p, f, sol, 0.0, sol.t[-1])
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
    sampled_peak = max(t[3] for t in telemetry)
    peak = max(extremes["maxTemp"], sampled_peak)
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
    """Hold illumination after radial turn for a finite command delay.

    Temperature and radius are tracked continuously over the whole delay leg,
    including its first state (the end of the preceding encounter).  Both the
    minimum and maximum temperature are reported.  The outcome accounts for
    contact and overheat during the leg, not only the final conic.
    """
    f, mu = setup(p)
    r, u, h = polar(p).y[:, -1] if state is None else state
    span = seconds * V / f.r

    def rhs(t, state):
        d, v, l = state
        ar, at, _, _ = light(p, f, d, v, l / d, radiation)
        return v, l * l / d**3 - mu / d**2 + ar, d * at

    s = solve_ivp(
        rhs,
        (0, span),
        [r, u, h],
        rtol=1e-11,
        atol=1e-13,
        method="DOP853",
        dense_output=True,
    )
    if not s.success:
        raise ArithmeticError()
    extremes = _path_extremes(p, f, s, 0.0, s.t[-1])
    d, v, l = s.y[:, -1]
    energy = (v * v + (l / d) ** 2) / 2 - mu / d
    e = math.sqrt(max(0, 1 + 2 * energy * (l / mu) ** 2))
    future = l * l / (mu * (1 + e)) if energy < 0 else d
    if energy >= 0 and v < 0:
        future = min(future, l * l / (mu * (1 + e)))
    closest = min(float(r), extremes["minRadius"], future)
    peak = extremes["maxTemp"]
    status = (
        "overheat"
        if peak > p["limit"]
        else (
            "impact"
            if closest < 1
            else "clearance" if closest < 5 else "bound" if energy < 0 else "flyby"
        )
    )
    return dict(
        seconds=seconds,
        closest=closest,
        energy=energy * V * V,
        status=status,
        peak=peak,
        minHeat=extremes["minTemp"],
        maxHeat=peak,
        coolest=extremes["minTemp"],
    )


def motion(years, distance=None):
    # Akeson et al. 2021 tables 8-9, AB barycenter. Linear drift only.  The
    # distance is the same source used by replay()'s travel time when campaign
    # passes it; default() is the frozen Mission 13 star.
    if distance is None:
        distance = STARS["A"][0]
    if not math.isfinite(distance) or distance <= 0:
        raise ValueError("Invalid distance")
    vt = 4.74047 * math.hypot(3639.95, 700.40) / 1000 * distance / LY_PER_PC
    return dict(
        transverseKms=vt,
        transverseAU=vt * years * YEAR / AU,
        radialAU=-22.3796 * years * YEAR / AU,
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


def _assessment(selected):
    """Evidence assessment with an explicit closed failure state."""
    try:
        from .evidence.api import assess

        result = assess(selected)
        if not isinstance(result, dict) or not isinstance(result.get("verdicts"), dict):
            raise ValueError("assessment returned an invalid record")
        return result
    except Exception as err:  # fail closed: never present an error as evidence
        return dict(
            status="unavailable",
            reason=f"{type(err).__name__}: {err}",
        )


def _window(selected):
    """Capture window with an explicit closed failure state."""
    try:
        from .evidence.kernel import Params
        from .evidence.uncertainty import boundaries

        result = boundaries(Params.from_atlas(selected))
        if not isinstance(result, dict):
            raise ValueError("window returned an invalid record")
        return result
    except Exception as err:  # fail closed: no partial window
        return dict(
            status="unavailable",
            reason=f"{type(err).__name__}: {err}",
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
    evidence = _assessment(selected)
    window = _window(selected)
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
        version=6,
        checks=checks,
        target=target,
        original=original,
        tuned=tuned,
        sweep=sweep,
        grid=grid,
        delays=delays,
        materials=materials,
        motion=motion(tuned["years"], Flight(tuned["params"]).distance),
        evidence=evidence,
        window=window,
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
