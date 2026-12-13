"""ATLAS single-star encounter. SI inputs internally, R_star and v_inf for ODEs."""

import math
from functools import lru_cache
import numpy as np
from scipy.integrate import quad, solve_ivp

C = 299792458.0
SUN = 3.828e26
R = 6.957e8
GM = 1.3271244e20
SB = 5.670374419e-8
START = 500.0
# light years, luminosity, radius, mass (solar units)
STARS = {
    "A": (4.36, 1.56, 1.224, 1.10),
    "B": (4.36, 0.56, 0.863, 0.91),
    "P": (4.246, 0.0017, 0.154, 0.122),
}
DEFAULT = dict(
    star="A",
    drive="sail",
    payload=1,
    area=100000,
    density=0.85,
    speed=4.6,
    offset=6,
    pitch=20,
    exponent=0,
    absorption=100,
    emissivity=0.8,
    limit=450,
)
LIMITS = dict(
    payload=(0.01, 100000),
    area=(10, 1000000),
    density=(0.76, 100),
    speed=(0.2, 20),
    offset=(0.1, 60),
    pitch=(-75, 75),
    exponent=(0, 60),
    absorption=(0, 10000),
    emissivity=(0.01, 1),
    limit=(100, 3000),
)


def params(options):
    if not isinstance(options, dict) or set(options) - DEFAULT.keys():
        raise ValueError()
    p = DEFAULT | options
    if p["star"] not in tuple(STARS) or p["drive"] not in ("sail", "coast"):
        raise ValueError()
    for k, (lo, hi) in LIMITS.items():
        if type(p[k]) not in (float, int) or not lo <= p[k] <= hi:
            raise ValueError(k)
    return p


def disk(u):
    # Stable 1 - (1-u²)^1.5 at arbitrarily small angular radii.
    return -math.expm1(1.5 * math.log1p(-min(u * u, 1 - 1e-15)))


@lru_cache
def integral(n):
    return quad(lambda u: disk(u) / u**2, 0, 1 / n, epsabs=1e-12)[0]


def radial(lum, radius, sigma, n=5):
    return (
        math.sqrt(2 * lum * SUN * integral(n) / (3 * math.pi * C * radius * R * sigma))
        / 1000
    )


def benchmark():
    exact = radial(1.56, 1.224, 8.6e-7)
    return dict(
        integral=integral(5),
        speed=exact,
        table=12919,
        percent=100 * (exact / 12919 - 1),
        multi=17050,
    )


class Flight:
    def __init__(self, p):
        self.p = p
        self.distance, lum, radius, mass = STARS[p["star"]]
        self.r = radius * R
        self.v = C * p["speed"] / 100
        self.mass = p["payload"] / 1000
        sail = p["drive"] == "sail"
        if sail:
            self.mass += p["density"] * p["area"] / 1e6
        self.sigma = self.mass / p["area"]
        self.g = mass * GM / self.r / self.v**2
        self.flux = lum * SUN / (4 * math.pi * self.r**2)
        alpha = p["absorption"] / 1e6
        self.k = (
            4 * self.flux * self.r / (3 * C * self.sigma * self.v**2) if sail else 0
        )
        self.thermal = (
            (self.flux * alpha / (2 * SB * p["emissivity"])) ** 0.25 if sail else 0
        )
        self.initial = math.sqrt(1 + 2 * self.g / START)

    def trajectory(self, offset, pitch, tol=2e-10):
        t = math.radians(pitch)
        n = self.p["exponent"]

        def angle(d):
            return t * min(1.0, 5.01 / d) ** n

        def heat(d):
            return self.thermal * math.cos(angle(d)) ** 0.25 / math.sqrt(d)

        def acc(x, y, lit):
            d = max(math.hypot(x, y), 1)
            theta = angle(d)
            cs, sn = math.cos(theta), math.sin(theta)
            pressure = self.k * disk(1 / d) * cs**2 if lit else 0.0
            a = pressure * cs - self.g / d**2
            return (
                (a * x - pressure * sn * y) / d,
                (a * y + pressure * sn * x) / d,
                pressure,
            )

        def leg(lit):
            def rhs(_, z):
                x, y, u, v, w = z
                ax, ay, f = acc(x, y, lit)
                theta = angle(math.hypot(x, y))
                cs, sn = math.cos(theta), math.sin(theta)
                work = (
                    f
                    * ((x * u + y * v) * cs + (x * v - y * u) * sn)
                    / max(math.hypot(x, y), 1)
                )
                return [u, v, ax, ay, work]

            return rhs

        def turn(_, z):
            return z[0] * z[2] + z[1] * z[3]

        def surface(_, z):
            return math.hypot(*z[:2]) - 1

        turn.terminal = surface.terminal = True
        surface.direction = -1
        z0 = [-math.sqrt(START**2 - offset**2), offset, self.initial, 0, 0]
        sol = solve_ivp(
            leg(True),
            (0, 4000),
            z0,
            method="DOP853",
            events=[turn, surface],
            rtol=tol,
            atol=tol * 0.01,
            dense_output=True,
            max_step=20,
        )
        if not sol.success or sol.status != 1:
            raise ArithmeticError("No turning point")
        end = sol.y[:, -1]
        near = math.hypot(*end[:2])
        hit = bool(len(sol.t_events[1]))
        temp = heat(near)
        # T^4 proportional to cos(theta)/d^2. Check stationary point and cap.
        if n and t:
            from scipy.optimize import brentq

            lo = max(near, 5.01)

            def slope(d):
                return n * angle(d) * math.tan(angle(d)) - 2

            peak = brentq(slope, lo, START) if slope(lo) > 0 else lo
            temp = max(temp, heat(peak))
        e2 = end[2] ** 2 + end[3] ** 2 - 2 * self.g / near
        status = (
            "impact"
            if hit
            else (
                "overheat"
                if temp > self.p["limit"]
                else "bound energy" if e2 < 0 else "flyby"
            )
        )
        # At stow, a radial turn under light need not be a gravity-only periapsis.
        h = end[0] * end[3] - end[1] * end[2]
        ecc = math.sqrt(max(0.0, 1 + e2 * (h / self.g) ** 2))
        peri = h * h / (self.g * (1 + ecc))
        if e2 < 0 and peri < 1:
            status = "impact"
        closest = min(near, peri) if e2 < 0 and not hit else near
        if status in ("bound energy", "flyby") and closest < 5:
            status = "clearance violation"
        period = None
        if e2 < 0 and not hit and peri >= 1:
            period = 2 * math.pi * self.g / (-e2) ** 1.5
        # More samples near the handoff. After stow, only gravity acts.
        time = sol.t[-1]
        samples = [(time * (1 - (1 - j / 150) ** 3), True) for j in range(151)]

        def point(t, z, lit):
            x, y, u, v, w = z
            d = math.hypot(x, y)
            return [
                float(i)
                for i in (
                    t * self.r / self.v,
                    x,
                    y,
                    math.hypot(u, v) * self.v / 1000,
                    heat(d) if lit else 0,
                    acc(x, y, lit)[2] * self.v**2 / self.r,
                )
            ]

        path = [point(t, sol.sol(t), lit) for t, lit in samples]
        if period and ecc < 0.995:
            # Uniform eccentric anomaly gives a full orbit even for long periods.
            a = -self.g / e2
            axis = end[:2] / near
            if near > a:
                axis = -axis
            normal = math.copysign(1, h) * np.array([-axis[1], axis[0]])
            start = math.pi if near > a else 0.0
            for j in range(1, 151):
                E = start + 2 * math.pi * j / 150
                pos = a * (
                    (math.cos(E) - ecc) * axis
                    + math.sqrt(1 - ecc**2) * math.sin(E) * normal
                )
                dt = (E - start - ecc * math.sin(E)) * period / (2 * math.pi)
                speed = math.sqrt(self.g * (2 / math.hypot(*pos) - 1 / a))
                path.append(point(time + dt, (*pos, speed, 0, 0), False))
        elif not hit:

            def exit_event(_, z):
                return math.hypot(*z[:2]) - START

            exit_event.terminal = True
            out = solve_ivp(
                leg(False),
                (0, 2000),
                end,
                method="DOP853",
                events=[exit_event, surface],
                dense_output=True,
                rtol=tol,
                atol=tol * 0.01,
                max_step=20,
            )
            if not out.success:
                raise ArithmeticError("Outbound propagation failed")
            for j in range(1, 151):
                dt = out.t[-1] * (j / 150) ** 3
                path.append(point(time + dt, out.sol(dt), False))
            if len(out.t_events[1]):
                status = "impact"
        return dict(
            offset=offset,
            pitch=pitch,
            closest=closest,
            stow=near,
            stowVelocity=[float(end[2]), float(end[3])],
            periodDays=period * self.r / self.v / 86400 if period else None,
            fullOrbit=bool(period and ecc < 0.995),
            apoapsis=(-self.g / e2) * (1 + ecc) if period else None,
            temperature=temp,
            status=status,
            exit=None if hit or e2 < 0 else math.sqrt(e2) * self.v / 1000,
            energyRatio=e2,
            gravityPeriapsis=peri,
            workError=abs(e2 - 1 - 2 * end[4]),
            path=path,
        )

    def optimize(self):
        # Independent vector midpoint integration up to the first radial turn.
        # Fixed inbound pitch, identical sail and arrival speed across candidates.
        b, t = np.meshgrid(np.linspace(0.1, 60, 64), np.linspace(-15, 65, 64))
        b = b.ravel()
        t = t.ravel()
        cs = np.cos(np.radians(t))
        sn = np.sin(np.radians(t))
        x = -np.sqrt(START**2 - b * b)
        y = b.copy()
        u = np.full_like(b, self.initial)
        v = np.zeros_like(b)

        def force(x, y):
            d = np.maximum(1, np.hypot(x, y))
            f = (
                -self.k
                * np.expm1(1.5 * np.log1p(-np.minimum(0.999999999, 1 / d**2)))
                * cs**2
            )
            a = f * cs - self.g / d**2
            return (a * x - f * sn * y) / d, (a * y + f * sn * x) / d

        for _ in range(520):
            d = np.hypot(x, y)
            active = (x * u + y * v < 0) & (d > 1)
            if not active.any():
                break
            ax, ay = force(x, y)
            dt = np.where(
                active, 0.035 * d / np.sqrt(u * u + v * v + d * np.hypot(ax, ay)), 0
            )
            hx, hy = force(x + u * dt / 2, y + v * dt / 2)
            x += (u + ax * dt / 2) * dt
            y += (v + ay * dt / 2) * dt
            u += hx * dt
            v += hy * dt
        d = np.hypot(x, y)
        valid = (
            (d >= 5)
            & (x * u + y * v >= 0)
            & (self.thermal * cs**0.25 / np.sqrt(d) <= self.p["limit"])
        )
        scores = u * u + v * v - 2 * self.g / d
        angular = x * v - y * u
        peri = angular**2 / (
            self.g * (1 + np.sqrt(np.maximum(0, 1 + scores * (angular / self.g) ** 2)))
        )
        valid &= (scores >= 0) | (peri >= 5)
        idx = np.flatnonzero(valid)
        shortlist = idx[np.argsort(scores[idx])[:6]]
        verified = []
        for i in shortlist:
            r = self.trajectory(float(b[i]), float(t[i]))
            if r["closest"] >= 5 and r["status"] in ("flyby", "bound energy"):
                verified.append((r["energyRatio"], i, r))
        result = dict(
            tested=len(b), screened=int(valid.sum()), checked=len(shortlist), best=None
        )
        if verified:
            _, i, best = min(verified, key=lambda a: a[0])
            fine = self.trajectory(best["offset"], best["pitch"], tol=2e-12)
            if (
                fine["closest"] >= 5
                and fine["status"] in ("flyby", "bound energy")
                and abs(fine["energyRatio"] - best["energyRatio"]) < 1e-6
                and fine["workError"] < 1e-6
            ):
                del fine["path"]
                result.update(
                    best=fine,
                    gridError=abs(float(scores[i]) - fine["energyRatio"]),
                    refinementError=abs(fine["energyRatio"] - best["energyRatio"]),
                )
        return result


def mission(options, search=False):
    p = params(options)
    f = Flight(p)
    beta = p["speed"] / 100
    inv = math.sqrt(1 - beta * beta)
    result = dict(
        version=4,
        params=p,
        mass=f.mass * 1000,
        sigma=f.sigma * 1e6,
        years=f.distance / beta,
        proper=f.distance * inv / beta,
        speed=f.v / 1000,
        energy=f.mass * f.v**2 / (inv * (1 + inv)),
        distance=f.distance,
        benchmark=benchmark(),
        radial=(
            radial(STARS[p["star"]][1], STARS[p["star"]][2], f.sigma) if f.k else None
        ),
        encounter=f.trajectory(p["offset"], p["pitch"]),
    )
    if search and f.k:
        result["search"] = Flight(p | {"exponent": 0}).optimize()
    return result
