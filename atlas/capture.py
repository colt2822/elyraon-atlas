"""Mission 001. Reverse shooting, forward Cartesian replay and polar cross-check."""

import math
from itertools import product
from scipy.integrate import solve_ivp
from .interstellar import (
    C,
    GM,
    START,
    STARS,
    LegacyFlight,
    disk,
    legacy_mission,
    legacy_params,
    mission,
)

BASE = dict(speed=2, offset=21.96825396825397, pitch=47.22222222222222)
TARGET = 5.01


def shoot(pitch, n):
    f = LegacyFlight(legacy_params(BASE))

    def rhs(_, z):
        x, y, u, v = z
        d = math.hypot(x, y)
        theta = math.radians(pitch) * min(1.0, TARGET / d) ** n
        k = f.k * disk(1 / d) * math.cos(theta) ** 2
        radial = k * math.cos(theta) - f.g / d**2
        tangent = k * math.sin(theta)
        return u, v, (x * radial - y * tangent) / d, (x * tangent + y * radial) / d

    def far(_, z):
        return math.hypot(*z[:2]) - START

    far.terminal = True
    s = solve_ivp(
        rhs,
        (0, -1800),
        [TARGET, 0, 0, -1.2 * math.sqrt(f.g / TARGET)],
        events=far,
        rtol=2e-12,
        atol=2e-14,
        method="DOP853",
    )
    if s.status != 1:
        raise ArithmeticError()
    x, y, u, v = s.y[:, -1]
    speed = math.sqrt(u * u + v * v - 2 * f.g / START) * f.v * 100 / C
    return legacy_params(
        dict(
            speed=speed,
            offset=float((y * u - x * v) / math.hypot(u, v)),
            pitch=pitch,
            exponent=n,
        )
    )


def verify(p, e):
    """Independent SI polar RK45 inbound. Continue one period under gravity."""
    f = LegacyFlight(p)
    mu = GM * STARS[p["star"]][3]

    def rhs(_, z, lit=True):
        r, v, h = z
        a = math.radians(p["pitch"]) * min(1.0, TARGET * f.r / r) ** p["exponent"]
        force = 0.0
        if lit and f.k:
            factor = 1 - (1 - (f.r / r) ** 2) ** 1.5
            force = 4 * f.flux / (3 * C * f.sigma) * factor * math.cos(a) ** 2
        return (
            v,
            h * h / r**3 - mu / r**2 + force * math.cos(a),
            r * force * math.sin(a),
        )

    def turning(_, z):
        return z[1]

    turning.terminal = True
    speed = math.sqrt(f.v**2 + 2 * mu / (START * f.r))
    h = -p["offset"] * f.r * speed
    v = -math.sqrt(speed**2 - (h / (START * f.r)) ** 2)
    sol = solve_ivp(
        rhs,
        (0, 4000 * f.r / f.v),
        [START * f.r, v, h],
        events=turning,
        rtol=2e-12,
        atol=1e-9,
    )
    if sol.status != 1:
        raise ArithmeticError()
    r, v, h = sol.y[:, -1]
    energy = (v * v + (h / r) ** 2) / 2 - mu / r
    if energy >= 0:
        raise ArithmeticError()
    a = -mu / (2 * energy)
    period = 2 * math.pi * math.sqrt(a**3 / mu)

    def orbit(t, z):
        return (*rhs(t, z[:3], False), z[2] / z[0] ** 2)

    out = solve_ivp(
        orbit,
        (0, period),
        [r, v, h, 0],
        rtol=1e-11,
        atol=1e-9,
        t_eval=[period / 2, period],
    )
    if not out.success:
        raise ArithmeticError()
    near = min(r, out.y[0, 0]) / f.r
    closure = math.hypot(out.y[0, 1] - r, r * (abs(out.y[3, 1]) - 2 * math.pi))
    passed = bool(
        e["status"] == "bound energy"
        and near >= 5
        and abs(near - e["closest"]) < 1e-6
        and abs(r / f.r - e["stow"]) < 1e-6
        and abs(period / 86400 - e["periodDays"]) < 1e-5 * e["periodDays"]
        and closure < max(10, 1e-8 * a)
        and e["workError"] < 1e-7
    )
    return dict(
        passed=passed,
        closest=near,
        periodDays=period / 86400,
        closureMeters=closure,
        energy=energy,
    )


def investigate():
    """Frozen historical research campaign. Uses the legacy solver only."""
    rows = []

    def trial(pitch, n):
        p = shoot(pitch, n)
        rows.append(p)

    for pitch in (5, 25, 45, 60, 70, 75):
        for n in (0, 4, 8, 16, 24, 36, 48, 60):
            trial(pitch, n)
    top = max(rows, key=lambda p: p["speed"])
    for pitch in range(top["pitch"] - 4, min(75, top["pitch"] + 4) + 1, 2):
        for n in range(
            max(0, top["exponent"] - 6), min(60, top["exponent"] + 6) + 1, 2
        ):
            if not any(p["pitch"] == pitch and p["exponent"] == n for p in rows):
                trial(pitch, n)
    trial(40, 10)
    for p in sorted(rows, key=lambda p: -p["speed"])[:4]:
        r = legacy_mission(p)
        e = r["encounter"]
        if e["status"] != "bound energy":
            continue
        check = verify(p, e)
        if not check["passed"]:
            continue
        perturb = []
        for key, step in [("offset", 0.001), ("speed", 0.001), ("pitch", 0.1)]:
            for sign in (-1, 1):
                q = p | {key: p[key] + step * sign}
                if q["pitch"] > 75:
                    continue
                test = legacy_mission(q)["encounter"]
                perturb.append(
                    dict(
                        field=key,
                        delta=step * sign,
                        status=test["status"],
                        closest=test["closest"],
                    )
                )
        fastest = dict(params=p, years=r["years"], check=check, perturbations=perturb)
        for pitch, n in [(40, 10), (35, 10)]:
            q = shoot(pitch, n)
            cases = []
            for db, ds, dt in product((-1, 0, 1), repeat=3):
                z = q | dict(
                    offset=q["offset"] + db * 0.001,
                    speed=q["speed"] + ds * 0.001,
                    pitch=pitch + dt * 0.1,
                )
                flight = legacy_mission(z)
                en = flight["encounter"]
                proof = (
                    verify(z, en)
                    if en["status"] == "bound energy"
                    else {"passed": False}
                )
                cases.append(
                    dict(
                        params=z,
                        check=proof,
                        status=en["status"],
                        closest=en["closest"],
                        peak=en["temperature"],
                        years=flight["years"],
                        # Conservatively add the whole encounter even though
                        # the nominal cruise already covers its distance.
                        captureYears=flight["years"] + en["path"][150][0] / 31557600,
                    )
                )
            selected = legacy_mission(q)
            selected["research"] = dict(
                fastest=fastest,
                check=cases[13]["check"],
                trials=rows,
                cases=cases,
                under100=cases[13]["captureYears"] < 100,
            )
            if all(c["check"]["passed"] and c["captureYears"] < 100 for c in cases):
                return selected
        raise ArithmeticError("Stress tests failed")
    raise ArithmeticError("No verified capture")


legacy_investigate = investigate


def current_investigation(legacy=None):
    """Re-run the frozen capture reference inputs with the live relativistic model."""
    if legacy is None:
        legacy = investigate()
    p = legacy["params"]
    result = mission(p)
    research = legacy.get("research", {})
    result["historical"] = {
        "model": legacy.get("model", "legacy-v4"),
        "params": p,
        "years": legacy["years"],
        "status": legacy["encounter"]["status"],
        "closest": legacy["encounter"]["closest"],
        "peak": legacy["encounter"]["temperature"],
        "cases": len(research.get("cases", [])),
        "under100": research.get("under100"),
        "fastestYears": research.get("fastest", {}).get("years"),
    }
    return result
