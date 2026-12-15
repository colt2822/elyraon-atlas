"""Screening-only mechanism comparison for ASTRA003. No mechanism is proven here."""
import json
import math
import time
from dataclasses import replace

import numpy as np
from scipy.integrate import solve_ivp

from .. import kernel, trajectory
from .system import tuned

BASE_LAW = kernel.Law("quad", 6, 12)
FINE_LAW = kernel.Law("quad", 12, 24)
FURL_RES, FURL_RAMP = 1e-4, 1.0
SWITCH_RES, SWITCH_RAMP = 1e-5, 0.1
EDGE_RAMP = 0.5
DRIFT_DEG_PER_ORBIT = 0.1
HORIZON_PERIODS = 20
TARGETS_R = (5.01, 5.2)
START = time.monotonic()

class _Done(Exception):
    pass

def _base(target):
    """Measured Akeson 2021 Params retuned to stow at target (steer_R stays 5.01)."""
    return tuned(target)

def _ramp(t, dur, res):
    if t <= 0.0:
        return 1.0
    if t >= dur:
        return res
    return 1.0 + (res - 1.0) * t / dur

def _start_deg(p, y):
    """Sail pitch already commanded by the kernel at the current radius, in degrees.

    ``kernel.pitch_angle`` returns radians; blending from ``p.pitch_deg`` instead
    would impose a jump at 5.20 R where steer_R*R/r < 1.
    """
    r = float(np.hypot(y[0], y[1]))
    return math.degrees(float(kernel.pitch_angle(p, r)))

def _light_params(p, mode, meta, t, y):
    if mode == "baseline":
        return None
    ramp = float(meta["ramp_s"])
    if mode in ("furling", "switch"):
        return p, meta["law"], _ramp(t, ramp, meta["res"])
    target = meta["target_deg"]
    if ramp > 0.0 and t < ramp:
        u = t / ramp
        u = u * u * (3.0 - 2.0 * u)
        ang = _start_deg(p, y) + (target - _start_deg(p, y)) * u
    else:
        ang = target + meta.get("drift", 0.0) * (t - ramp) / meta["period"]
    return replace(p, pitch_deg=float(ang), exponent=0.0), meta["law"], 1.0

def _rhs(p, mode, meta):
    def f(t, y):
        r = np.hypot(y[0], y[1])
        a = -p.mu * y[:2] / r ** 3
        q = _light_params(p, mode, meta, t, y)
        if q is not None:
            pp, law, s = q
            a = a + s * kernel.light(pp, law, y[:2], y[2:]).accel[:2]
        return np.array([y[2], y[3], a[0], a[1]])
    return f

def _events(p, y0):
    r5 = 5.0 * p.R
    esc = max(100.0 * p.R, 10.0 * np.hypot(*y0[:2]))

    def below(t, y):
        return np.hypot(y[0], y[1]) - r5
    below.terminal, below.direction = True, -1

    def escape(t, y):
        return np.hypot(y[0], y[1]) - esc
    escape.terminal, escape.direction = True, 1

    def peri(t, y):
        return y[0] * y[2] + y[1] * y[3]
    peri.terminal = False
    return [below, escape, peri]

def _integrate(f, t0, t1, y0, events, rtol=1e-9):
    sol = solve_ivp(f, (t0, t1), y0, method="DOP853", rtol=rtol,
                    atol=np.array([1e-3, 1e-3, 1e-6, 1e-6]),
                    events=events, dense_output=True)
    if not sol.success:
        raise RuntimeError(sol.message)
    return sol

def _event_status(sol):
    if sol.status != 1:
        return "completed"
    if len(sol.t_events[0]):
        return "below_5R"
    if len(sol.t_events[1]):
        return "escape"
    return "event"

def _min_r(y0, sols):
    rmin = np.hypot(*y0[:2])
    for sol in sols:
        rmin = min(rmin, np.hypot(sol.y[0], sol.y[1]).min())
        for arr in sol.y_events:
            if arr.size:
                rmin = min(rmin, np.hypot(arr[:, 0], arr[:, 1]).min())
    return float(rmin)

def _revolutions(sols, samples=4096):
    """Actual completed revolutions, unwrapped from dense sampling of each leg."""
    turned = 0.0
    for sol in sols:
        if sol.sol is not None and sol.t[-1] > sol.t[0]:
            ts = np.linspace(sol.t[0], sol.t[-1], samples)
            ys = sol.sol(ts)
            x, y = ys[0], ys[1]
        else:
            x, y = sol.y[0], sol.y[1]
        if x.size < 2:
            continue
        th = np.unwrap(np.arctan2(y, x))
        turned += float(th[-1] - th[0])
    return abs(turned) / (2.0 * np.pi)

def _temp_at(p, mode, meta, t, y):
    q = _light_params(p, mode, meta, t, y)
    if q is None:
        return 0.0
    pp, law, s = q
    return float(kernel.temperature(p, s * kernel.light(pp, law, y[:2], y[2:]).absorbed))

def _peak_T(p, mode, meta, sols, samples=97):
    best = 0.0
    for sol in sols:
        if sol.sol is None:
            continue
        for t in np.linspace(sol.t[0], sol.t[-1], samples):
            best = max(best, _temp_at(p, mode, meta, t, sol.sol(t)))
    return best

def _residual_metrics(p, mode, meta, t, y):
    q = _light_params(p, mode, meta, t, y)
    if q is None:
        return 0.0, 0.0
    pp, law, s = q
    F = s * kernel.light(pp, law, y[:2], y[2:]).force[:2]
    F0 = kernel.light(replace(pp, pitch_deg=0.0, exponent=0.0),
                      law, y[:2], y[2:]).force[:2]
    n, n0 = np.linalg.norm(F), np.linalg.norm(F0)
    if n0 == 0.0:
        return 0.0, 0.0
    er = y[:2] / np.hypot(y[0], y[1])
    trans = math.sqrt(max(0.0, n * n - (F @ er) ** 2)) / n if n else 0.0
    return float(n / n0), float(trans)

def _h(y):
    return float(y[0] * y[3] - y[1] * y[2])

def _rel(a, b):
    return float(abs(a - b) / max(abs(b), 1e-30))

def _elems(p, y):
    try:
        e = trajectory.elements(p, y)
        return {k: float(v) for k, v in e.items()
                if isinstance(v, (int, float, np.floating))}
    except Exception:
        return {}

def _specs():
    return [
        ("baseline", "baseline", {"ramp_s": 0.0, "law": BASE_LAW}),
        ("furling", "furling", {"ramp_s": FURL_RAMP, "res": FURL_RES,
                                "law": BASE_LAW}),
        ("switchable", "switch", {"ramp_s": SWITCH_RAMP, "res": SWITCH_RES,
                                  "law": BASE_LAW}),
        ("edge", "edge", {"ramp_s": EDGE_RAMP, "law": BASE_LAW,
                          "target_deg": 90.0, "drift": 0.0}),
        ("drift_0.1deg_per_orbit", "drift", {"ramp_s": EDGE_RAMP, "law": BASE_LAW,
                                             "target_deg": 90.0,
                                             "drift": DRIFT_DEG_PER_ORBIT}),
        ("edge_0.5deg_fine", "edge", {"ramp_s": EDGE_RAMP, "law": FINE_LAW,
                                      "target_deg": 90.0 - 0.5, "drift": 0.0}),
    ]

def _run(target, name, mode, meta0, t_turn, y_turn, el_turn, period):
    meta = dict(meta0)
    meta["period"] = period
    meta.setdefault("ramp_s", 0.0)
    ramp = float(meta["ramp_s"])
    horizon = HORIZON_PERIODS * period if period > 0.0 else 0.0
    f = _rhs(target, mode, meta)
    events = _events(target, y_turn)
    sols, y, t, status, reason = [], y_turn.copy(), 0.0, "completed", None
    try:
        # Ramp phase: powered transition of the sail, distinct from the dwell.
        if ramp > 0.0:
            sol = _integrate(f, 0.0, min(ramp, horizon), y, events)
            sols.append(sol)
            y, t = sol.y[:, -1], sol.t[-1]
            if sol.status == 1:
                status = _event_status(sol)
                raise _Done
        # Dwell phase: hold the mechanism for the rest of the horizon.
        if horizon > t:
            sol = _integrate(f, t, horizon, y, events)
            sols.append(sol)
            y, t = sol.y[:, -1], sol.t[-1]
            status = _event_status(sol)
    except _Done:
        pass
    except Exception as err:
        status, reason = "error", repr(err)

    rmin = _min_r(y_turn, sols)
    h0, h1 = _h(y_turn), _h(y)
    peak = _peak_T(target, mode, meta, sols)
    if sols and ramp > 0.0:
        y_res, t_res = sols[0].y[:, -1], sols[0].t[-1]
    else:
        y_res, t_res = y_turn, 0.0
    frac, trans = _residual_metrics(target, mode, meta, t_res, y_res)
    revs = _revolutions(sols)
    rev_short = bool(period > 0.0 and revs < HORIZON_PERIODS * (1.0 - 1e-6))
    per_short = bool(period > 0.0 and t < horizon * (1.0 - 1e-9))
    dwell = max(0.0, t - min(ramp, t))
    flags = []
    if rev_short:
        flags.append("fewer_than_20_revolutions")
    if per_short:
        flags.append("fewer_than_20_nominal_periods")
    if status != "completed":
        flags.append(status)
    out = {
        "target_R": float(np.hypot(*y_turn[:2]) / target.R),
        "nominal_period_s": float(period),
        "horizon_periods": int(HORIZON_PERIODS),
        "horizon_s": float(horizon),
        "periods_elapsed": float(t / period) if period > 0.0 else 0.0,
        "reached_20_periods": bool(period > 0.0 and t >= horizon * (1.0 - 1e-9)),
        "revolutions_completed": float(revs),
        "revolutions_required": int(HORIZON_PERIODS),
        "revolutions_short": rev_short,
        "ramp_s": float(ramp),
        "dwell_s": float(dwell),
        "dwell_periods": float(dwell / period) if period > 0.0 else 0.0,
        "flags": flags,
        "mechanism": name,
        "status": status,
        "reason": reason,
        "duration_s": float(t),
        "turn_R": float(np.hypot(*y_turn[:2]) / target.R),
        "min_R": float(rmin / target.R),
        "h0": h0,
        "h1": h1,
        "delta_h": h1 - h0,
        "h_rel_change": _rel(h1, h0),
        "peak_T_K_approx": peak,
        "residual_fraction_vs_faceon": frac,
        "residual_transverse_fraction": trans,
        "elements_at_turn": {k: float(v) for k, v in el_turn.items()
                              if isinstance(v, (int, float, np.floating))},
        "elements_at_end": _elems(target, y),
    }
    if mode == "baseline":
        out["gravity_closure"] = {
            "energy_rel": _rel(_elems(target, y).get("energy_J_kg", 0.0),
                               el_turn.get("energy_J_kg", 1.0)),
            "h_rel": _rel(h1, h0),
            "periapsis_rel": _rel(_elems(target, y).get("periapsis_R", 0.0),
                                  el_turn.get("periapsis_R", 1.0)),
        }
    return out

def main():
    cases = []
    for target_r in TARGETS_R:
        if time.monotonic() - START > 110.0:
            cases.append({"target_R": target_r, "status": "skipped_time_budget"})
            continue
        p = _base(target_r)
        try:
            t_turn, y_turn, _ = trajectory.to_turn(p, kernel.Law(), rtol=1e-10)
            r0 = float(np.hypot(*y_turn[:2]))
            p = replace(p, pitch_deg=math.degrees(
                float(kernel.pitch_angle(p, r0))))
            el_turn = trajectory.elements(p, y_turn)
            pd = el_turn.get("period_d")
            if pd is not None and np.isfinite(pd) and pd > 0.0:
                period = float(pd) * 86400.0
            else:
                period = float(2.0 * np.pi * math.sqrt(r0 ** 3 / p.mu))
        except Exception as err:
            for name, mode, meta in _specs():
                cases.append({
                    "target_R": target_r, "mechanism": name, "status": "no_turn_or_error",
                    "reason": repr(err), "screen_only": True,
                })
            continue

        for name, mode, meta in _specs():
            if time.monotonic() - START > 115.0:
                cases.append({"target_R": target_r, "mechanism": name,
                              "status": "skipped_time_budget"})
                continue
            try:
                cases.append(_run(p, name, mode, meta, t_turn, y_turn, el_turn, period))
            except Exception as err:
                cases.append({"target_R": target_r, "mechanism": name,
                              "status": "error", "reason": repr(err)})

    result = {
        "screen_only": True,
        "mechanism_proven": False,
        "twenty_orbits_verified": False,
        "note": ("Explicit screening only; no mechanism is proven. Every case "
                 "requests 20 nominal periods and reports its own reached "
                 "periods and unwrapped revolutions; no aggregate claim is made."),
        "nominal_periods_requested": HORIZON_PERIODS,
        "targets_R": list(TARGETS_R),
        "cases": cases,
        "cases_reaching_20_periods": sum(
            1 for c in cases if c.get("reached_20_periods") is True),
        "cases_short_of_20_periods": sum(
            1 for c in cases if c.get("reached_20_periods") is False),
        "cases_short_of_20_revolutions": sum(
            1 for c in cases if c.get("revolutions_short") is True),
        "error_count": sum(1 for c in cases
                           if c.get("status") in ("error", "no_turn_or_error")),
        "elapsed_s": float(time.monotonic() - START),
    }
    print(json.dumps(result, indent=2, sort_keys=True))

if __name__ == "__main__":
    main()
