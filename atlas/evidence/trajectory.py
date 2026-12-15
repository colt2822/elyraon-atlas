"""Encounter propagation: sail-on leg to the first radial turn, stow, then Kepler.

Two integrators: SciPy DOP853, and a self-contained RK4 with its own event location.
"""
from dataclasses import dataclass

import numpy as np
from scipy.integrate import solve_ivp

from . import constants as k
from .kernel import C, Law, light, temperature

YEAR = k.JULIAN_YEAR.value


@dataclass(frozen=True)
class Stow:
    delay_s: float = 0.0       # sail stays fully deployed and steering after the turn
    ramp_s: float = 0.0        # then light coupling falls linearly over this time
    residual: float = 0.0      # optical coupling left after stowing (fraction of full sail)


def initial(p):
    Rr = p.R_ref_sun * k.R_SUN.value
    S, b = p.start_R, p.offset
    v = np.sqrt((p.speed_pct / 100 * C) ** 2 + 2 * p.mu / (S * Rr))
    return np.array([-np.sqrt(S * S - b * b) * Rr, b * Rr, v, 0.0])


def rhs(p, law, scale=lambda t: 1.0, extra=None):
    def f(t, s):
        r = np.hypot(s[0], s[1])
        a = -p.mu * s[:2] / r ** 3
        w = scale(t)
        if w:
            a = a + w * light(p, law, s[:2], s[2:]).accel[:2]
        if extra is not None:
            a = a + extra(t, s)
        return np.array([s[2], s[3], a[0], a[1]])
    return f


def _solve(f, t0, t1, y0, rtol, events=None):
    atol = np.array([1e-3, 1e-3, 1e-6, 1e-6]) * (rtol / 1e-10)
    sol = solve_ivp(f, (t0, t1), y0, method="DOP853", rtol=rtol, atol=atol,
                    events=events, dense_output=True)
    if not sol.success:
        raise ArithmeticError(sol.message)
    return sol


class NoRadialTurn(ArithmeticError):
    """The sail hit the star, or never turned around, so it cannot be stowed."""


def to_turn(p, law, rtol=1e-12, extra=None):
    """Integrate to v_r = 0. Restarts at the steering-law corner, where a'(r) jumps."""
    def turn(t, s):
        return (s[0] * s[2] + s[1] * s[3]) / np.hypot(s[0], s[1])
    turn.terminal, turn.direction = True, 1

    def corner(t, s):
        return np.hypot(s[0], s[1]) - p.steer_R * p.R
    corner.terminal = True

    def surface(t, s):
        return np.hypot(s[0], s[1]) - 1.001 * p.R
    surface.terminal = True

    t, y, legs = 0.0, initial(p), []
    f = rhs(p, law, extra=extra)
    for _ in range(12):
        sol = _solve(f, t, 1e9, y, rtol, [turn, corner, surface])
        legs.append(sol)
        t, y = sol.t[-1], sol.y[:, -1]
        if sol.status != 1 or sol.t_events[2].size:
            raise NoRadialTurn("surface contact" if sol.status == 1 else "no turn")
        if sol.t_events[0].size:
            return t, y, legs
        sol = _solve(f, t, t + 1e-3, y, rtol)       # step off the corner, then re-arm
        legs.append(sol)
        t, y = sol.t[-1], sol.y[:, -1]
    raise NoRadialTurn("corner loop")


def elements(p, y):
    pos, v = y[:2], y[2:]
    r = np.hypot(*pos)
    eps = v @ v / 2 - p.mu / r
    h = pos[0] * v[1] - pos[1] * v[0]
    e = np.sqrt(max(0.0, 1 + 2 * eps * h * h / p.mu ** 2))
    rp = h * h / p.mu / (1 + e)
    vr = (pos @ v) / r
    out = dict(r_off_R=r / p.R, v_r_m_s=vr, v_t_kms=h / r / 1e3, energy_J_kg=eps, eccentricity=e,
               periapsis_R=rp / p.R)
    if eps < 0:
        sa = -p.mu / (2 * eps)
        out.update(future_min_R=rp / p.R, period_d=2 * np.pi * np.sqrt(sa ** 3 / p.mu) / 86400)
    else:
        out.update(future_min_R=(r if vr >= -1e-3 else rp) / p.R, v_inf_kms=np.sqrt(2 * eps) / 1e3)
    return out


def peak_temperature(p, law, legs, sub=12):
    """Continuous maximum (dense output, then local refinement), and the sampled minimum radius."""
    ts, Ts, rmin = [], [], np.inf
    for s in legs:
        tt = np.unique(np.concatenate([np.linspace(a, b, sub) for a, b in zip(s.t[:-1], s.t[1:])]))
        for t in tt:
            y = s.sol(t)
            ts.append(t)
            Ts.append(temperature(p, light(p, law, y[:2], y[2:]).absorbed))
            rmin = min(rmin, np.hypot(*y[:2]))
    i = int(np.argmax(Ts))
    lo, hi, best = ts[max(i - 1, 0)], ts[min(i + 1, len(ts) - 1)], Ts[i]
    for s in legs:
        a, b = max(lo, s.t[0]), min(hi, s.t[-1])
        if b > a:
            for t in np.linspace(a, b, 201):
                y = s.sol(t)
                best = max(best, temperature(p, light(p, law, y[:2], y[2:]).absorbed))
    return best, rmin


def status_of(out, limit_K):
    lowest = min(out["sail_min_R"], out["future_min_R"])
    if lowest <= 1:
        return "impact"
    if out.get("peak_T_K", 0) > limit_K:
        return "overheat"
    if lowest < 5 - 1e-6:
        return "clearance"
    return "bound" if out["energy_J_kg"] < 0 else "flyby"


def encounter(p, law=Law(), stow=Stow(), rtol=1e-12, thermal=True, turn=None, extra=None):
    """Full outcome of one encounter. `turn` may pass in a previous to_turn() result."""
    try:
        t0, y0, legs = turn or to_turn(p, law, rtol, extra)
    except NoRadialTurn as err:
        return dict(status="no_turn", reason=str(err), sail_min_R=0.0, future_min_R=0.0)
    legs, t, y = list(legs), t0, y0
    if stow.delay_s:
        s = _solve(rhs(p, law, extra=extra), t, t + stow.delay_s, y, rtol)
        legs.append(s)
        t, y = s.t[-1], s.y[:, -1]
    if stow.ramp_s:
        start = t
        scale = lambda u: max(stow.residual, 1 - (1 - stow.residual) * (u - start) / stow.ramp_s)
        s = _solve(rhs(p, law, scale, extra), t, t + stow.ramp_s, y, rtol)
        legs.append(s)
        t, y = s.t[-1], s.y[:, -1]
    out = elements(p, y)
    out.update(t_turn_s=t0, t_off_s=t, turn_R=np.hypot(*y0[:2]) / p.R, state=[float(q) for q in y])
    if thermal:
        out["peak_T_K"], rmin = peak_temperature(p, law, legs)
    else:
        rmin = min(np.hypot(*y0[:2]), min(np.hypot(*s.y[:2]).min() for s in legs))
    out["sail_min_R"] = rmin / p.R
    out["status"] = status_of(out, p.limit_K)
    return {k_: (float(v) if isinstance(v, np.floating) else v) for k_, v in out.items()}


def residual_unbinding_fraction(p, y):
    """Radial inverse-square light on the stowed sail that would cancel the binding energy."""
    r = np.hypot(*y[:2])
    lightness = (2 - p.absorption) * p.L * p.area / (4 * np.pi * C * p.mass * p.mu)
    return (1 - (y[2:] @ y[2:]) * r / (2 * p.mu)) / lightness, lightness


def years_to_arrive(p, t_turn_s, distance_ly):
    """ATLAS convention: cruise the whole distance at v_inf, plus the encounter."""
    return distance_ly * 100 / p.speed_pct + t_turn_s / YEAR


def reverse_shoot(p, law, stow_R, vt_ratio=1.2, rtol=1e-12):
    """Entry speed and offset that reach a chosen stow state (backward integration)."""
    r = stow_R * p.R
    y = np.array([r, 0.0, 0.0, -vt_ratio * np.sqrt(p.mu / r)])
    Rr = p.R_ref_sun * k.R_SUN.value

    def edge(t, s):
        return np.hypot(s[0], s[1]) - p.start_R * Rr
    edge.terminal = True

    s = _solve(rhs(p, law), 0, -1e9, y, rtol, [edge])
    if s.status != 1:
        raise ArithmeticError("reverse integration did not reach the start radius")
    z = s.y[:, -1]
    v = np.hypot(z[2], z[3])
    speed = np.sqrt(v * v - 2 * p.mu / (p.start_R * Rr)) / C * 100
    offset = -(z[0] * z[3] - z[1] * z[2]) / v / Rr
    from dataclasses import replace
    return replace(p, speed_pct=float(speed), offset=float(offset), steer_R=p.steer_R)


def rk4_turn(p, law, eta=0.01, extra=None):
    """Independent of SciPy: fixed-fraction RK4, turn located by bisecting the last step.

    Returns (t, state, work_residual). work_residual is the relative failure of
    v^2/2 - mu/r - integral(a_light . v) dt to stay constant.
    """
    f_base = rhs(p, law, extra=extra)

    def f(t, z):
        d = f_base(t, z[:4])
        aL = d[2:4] + p.mu * z[:2] / np.hypot(z[0], z[1]) ** 3
        return np.array([*d, aL @ z[2:4]])

    def step(t, z, h):
        k1 = f(t, z)
        k2 = f(t + h / 2, z + h / 2 * k1)
        k3 = f(t + h / 2, z + h / 2 * k2)
        k4 = f(t + h, z + h * k3)
        return z + h / 6 * (k1 + 2 * k2 + 2 * k3 + k4)

    vr = lambda z: (z[0] * z[2] + z[1] * z[3]) / np.hypot(z[0], z[1])
    z = np.array([*initial(p), 0.0])
    inv0 = (z[2] ** 2 + z[3] ** 2) / 2 - p.mu / np.hypot(z[0], z[1])
    t = 0.0
    for _ in range(2_000_000):
        r = np.hypot(z[0], z[1])
        acc = np.linalg.norm(f(t, z)[2:4])
        h = eta * min(r / np.hypot(z[2], z[3]), np.sqrt(r / acc))
        nxt = step(t, z, h)
        rc = p.steer_R * p.R
        if (r - rc) * (np.hypot(nxt[0], nxt[1]) - rc) < 0:      # land on the corner
            h = _bisect(lambda u: np.hypot(*step(t, z, u)[:2]) - rc, h)
            nxt = step(t, z, h)
        if vr(z) < 0 <= vr(nxt):
            h = _bisect(lambda u: vr(step(t, z, u)), h)
            z, t = step(t, z, h), t + h
            inv = (z[2] ** 2 + z[3] ** 2) / 2 - p.mu / np.hypot(z[0], z[1]) - z[4]
            return t, z[:4], float(abs(inv / inv0 - 1))
        if np.hypot(nxt[0], nxt[1]) <= p.R:
            raise NoRadialTurn("surface contact")
        z, t = nxt, t + h
    raise NoRadialTurn("step limit")


def _bisect(g, h, iterations=60):
    lo, hi, sign = 0.0, h, g(0.0) < 0
    for _ in range(iterations):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if (g(mid) < 0) == sign else (lo, mid)
    return (lo + hi) / 2
