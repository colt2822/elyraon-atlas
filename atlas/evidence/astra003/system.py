"""Mission 003 phase 2: retuning, far-field light, companion and convergence evidence."""
import json
from dataclasses import replace

import numpy as np

from .. import constants as k
from ..kernel import C, Law, Params, normal
from ..trajectory import Stow, encounter, reverse_shoot, rk4_turn, years_to_arrive

FROZEN = Params(speed_pct=4.365173083222335, offset=1.0129121632256204,
                pitch_deg=40, exponent=10)
REFERENCE_DISTANCE_LY = 4.36


def measured(start_R=500.0):
    return replace(Params().star("akeson2021"), start_R=start_R)


def tuned(radius):
    """Retune the measured Akeson 2021 model at start_R=500 R to stow at radius R."""
    return reverse_shoot(measured(500.0), Law(), radius, rtol=1e-10)


def kepler_b(p, t, orient):
    """Companion B position on its Kepler orbit, initialized at +/- periastron at t=0."""
    a_au = k.ORBIT["a_arcsec"] / k.ORBIT["parallax_arcsec"]
    e = k.ORBIT["e"]
    a = a_au * k.AU.value
    mu = (p.M_sun + k.ALPHA_CEN_B["M"].value) * k.GM_SUN.value
    M = np.sqrt(mu / a ** 3) * t
    E = M
    for _ in range(20):
        E -= (E - e * np.sin(E) - M) / (1.0 - e * np.cos(E))
    x = a * (np.cos(E) - e)
    y = a * np.sqrt(1.0 - e * e) * np.sin(E)
    return orient * np.array([x, y, 0.0])


def companion_extra(p, orient, light_on=False, tide_on=False):
    """B tide and projected radiation pressure at B's instantaneous Kepler position."""
    LB = k.ALPHA_CEN_B["L"].value * k.L_SUN.value
    muB = k.ALPHA_CEN_B["M"].value * k.GM_SUN.value

    def extra(t, s):
        x = np.array([s[0], s[1], 0.0])
        bpos = kepler_b(p, t, orient)
        d = x - bpos
        R = np.linalg.norm(d)
        a = np.zeros(2)
        if light_on and R > 0.0:
            N = normal(p, s[0], s[1])[2][:2]
            photon_direction = d[:2] / R
            c = photon_direction @ N
            P = LB / (4.0 * np.pi * R * R * C)
            a += (P * p.area * abs(c) *
                  (p.absorption * photon_direction + 2.0 * (1.0 - p.absorption) * c * N) /
                  p.mass)
        if tide_on:
            rb = np.linalg.norm(bpos)
            a += muB * ((bpos[:2] - x[:2]) / R ** 3 - bpos[:2] / rb ** 3)
        return a

    return extra


def companion_heating(p):
    e = k.ORBIT["e"]
    a_au = k.ORBIT["a_arcsec"] / k.ORBIT["parallax_arcsec"]
    q_au = a_au * (1.0 - e)
    R = q_au * k.AU.value
    LB = k.ALPHA_CEN_B["L"].value * k.L_SUN.value
    flux = LB / (4.0 * np.pi * R * R)
    absorbed = p.absorption * p.area * flux
    T = (absorbed / (2.0 * p.emissivity * k.SIGMA_SB.value * p.area)) ** 0.25
    mu = (p.M_sun + k.ALPHA_CEN_B["M"].value) * k.GM_SUN.value
    v = np.sqrt(mu * (1.0 + e) / R)
    return {"periastron_AU": q_au, "distance_m": R, "relative_speed_km_s": v / 1e3,
            "flux_W_m2": flux, "absorbed_W": absorbed, "T_B_upper_K": T}


def record(name, p, rtol=1e-10, extra=None, dist=None):
    try:
        out = encounter(p, Law(), Stow(), rtol=rtol, extra=extra)
    except Exception as exc:
        return {"name": name, "status": "error", "error": str(exc),
                "speed_pct": p.speed_pct, "offset": p.offset, "start_R": p.start_R}
    keys = ("status", "reason", "r_off_R", "energy_J_kg", "sail_min_R",
            "future_min_R", "peak_T_K", "t_turn_s", "t_off_s", "turn_R",
            "periapsis_R", "eccentricity", "v_inf_kms", "v_r_m_s", "v_t_kms")
    rec = {"name": name, "start_R": p.start_R, "speed_pct": p.speed_pct,
           "offset": p.offset}
    for key in keys:
        if key in out:
            rec[key] = out[key]
    rec["years_to_arrive"] = years_to_arrive(
        p, out.get("t_turn_s", 0.0),
        dist if dist is not None else k.STARS["akeson2021"]["distance_ly"].value)
    rec["clearance_R"] = min(out.get("sail_min_R", 0.0),
                             out.get("future_min_R", 0.0))
    return rec


def convergence(p):
    rows, diffs = [], {}
    for rtol in (1e-9, 1e-12):
        try:
            o = encounter(p, Law(), Stow(), rtol=rtol)
            rows.append({"rtol": rtol, **{key: o.get(key) for key in
                        ("t_turn_s", "r_off_R", "energy_J_kg", "sail_min_R",
                         "future_min_R", "peak_T_K", "status")}})
        except Exception as exc:
            rows.append({"rtol": rtol, "error": str(exc)})
    if len(rows) == 2 and "error" not in rows[0] and "error" not in rows[1]:
        for key in ("t_turn_s", "r_off_R", "energy_J_kg", "sail_min_R",
                    "future_min_R", "peak_T_K"):
            a, b = rows[0].get(key), rows[1].get(key)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                diffs[key] = abs(a - b) / max(abs(a), abs(b), 1e-300)
    out = {"runs": rows, "relative_differences": diffs}
    try:
        t, y, residual = rk4_turn(p, Law(), eta=0.02)
        out["rk4_independent_turn"] = {
            "t_turn_s": t,
            "turn_R": float(np.hypot(*y[:2]) / p.R),
            "work_residual": residual,
        }
    except Exception as exc:
        out["rk4_independent_turn"] = {"error": str(exc)}
    return out


def main():
    m501 = tuned(5.01)
    m520 = tuned(5.20)
    measured_dist = k.STARS["akeson2021"]["distance_ly"].value

    cases = [
        record("frozen_mission13_ref_distance_4.36", FROZEN, rtol=1e-9,
               dist=REFERENCE_DISTANCE_LY),
        record("frozen_mission13_measured_distance", FROZEN, rtol=1e-9,
               dist=measured_dist),
        record("measured_akeson2021_stow501", m501, rtol=1e-9, dist=measured_dist),
        record("measured_akeson2021_stow520", m520, rtol=1e-9, dist=measured_dist),
    ]

    Rr = m501.R_ref_sun * k.R_SUN.value
    v_inf = m501.speed_pct / 100.0 * C
    v500 = np.sqrt(v_inf ** 2 + 2.0 * m501.mu / (500.0 * Rr))
    v5000 = np.sqrt(v_inf ** 2 + 2.0 * m501.mu / (5000.0 * Rr))
    far_h = replace(m501, start_R=5000.0, offset=m501.offset * v500 / v5000)
    far_ret = reverse_shoot(replace(m501, start_R=5000.0), Law(), 5.01, rtol=1e-10)
    cases.extend([
        record("far_5000R_same_angular_momentum", far_h, rtol=1e-9,
               dist=measured_dist),
        record("far_5000R_retuned_to_stow501", far_ret, rtol=1e-9,
               dist=measured_dist),
    ])

    heat = companion_heating(m501)
    e = k.ORBIT["e"]
    q_au = (k.ORBIT["a_arcsec"] / k.ORBIT["parallax_arcsec"]) * (1.0 - e)
    RB = q_au * k.AU.value
    vB = np.sqrt((m501.M_sun + k.ALPHA_CEN_B["M"].value) *
                 k.GM_SUN.value * (1.0 + e) / RB)

    for orient in (1.0, -1.0):
        tag = "plus" if orient > 0 else "minus"
        for name, light_on, tide_on in (("light", True, False),
                                        ("tide", False, True),
                                        ("light_tide", True, True)):
            rec = record(f"B_{name}_{tag}", m501, rtol=1e-9,
                         extra=companion_extra(m501, orient, light_on, tide_on),
                         dist=measured_dist)
            if "peak_T_K" in rec:
                rec["peak_T_with_B_upper_K"] = (
                    rec["peak_T_K"] ** 4 + heat["T_B_upper_K"] ** 4) ** 0.25
            cases.append(rec)

    out = {
        "mission": "003",
        "phase": 2,
        "cases": cases,
        "tuned": {
            "5.01": {"speed_pct": m501.speed_pct, "offset": m501.offset},
            "5.20": {"speed_pct": m520.speed_pct, "offset": m520.offset},
        },
        "convergence": convergence(m501),
        "companion": {**heat, "periastron_velocity_km_s": vB / 1e3},
        "approximations": [
            "flat specular/absorbing sail, kernel optical coefficients",
            "reverse_shoot uses Law() and vt_ratio=1.2",
            "tuned(radius) retunes measured Akeson 2021 Params at start_R=500 R",
            "frozen Mission13 uses speed_pct=4.365173083222335, offset=1.0129121632256204, pitch_deg=40, exponent=10",
            "frozen reference distance is 4.36 ly; measured distance is Akeson 2021",
            "companion B follows a Keplerian orbit with A, initialized at +/- periastron",
            "B radiation uses projected sail normal: P*area*abs(c)*(alpha*d+2*(1-alpha)*c*N)/mass with P=L_B/(4*pi*R^2*c) and c=dot(d,N)",
            "B tide is differential point-mass acceleration at B's instantaneous Kepler position",
            "thermal peak includes A only; B heating is an independent upper bound",
            "5000 R same-asymptote case preserves v_inf and angular momentum by offset scaling",
            "5000 R retuned case reverse-shoots to stow at 5.01 R",
            "convergence compares two rtol values, 1e-9 and 1e-12",
        ],
        "reference_assumptions": {
            "star": "Akeson 2021 alpha Cen A L/R/M",
            "companion": "Akeson 2021 alpha Cen B, ORBIT constants",
            "frozen_mission13": "explicit frozen Params values, not Params()",
            "reference_distance_ly": REFERENCE_DISTANCE_LY,
        },
    }
    bad = [c.get("name", "?") for c in cases if c.get("status") == "error"]
    if bad:
        raise RuntimeError("status error in cases: %s" % ", ".join(bad))
    print(json.dumps(out, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
