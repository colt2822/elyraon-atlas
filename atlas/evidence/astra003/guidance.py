"""Simplified sensor-feedback falsification pilot for mission003.

This is a deliberately simplified model built only from the existing
Params/Law/light and trajectory/encounter machinery.  Every arm uses the same
one-command policy.  The controller receives a nominal model plus synthetic
sensor readings (state and radial light acceleration); it never receives the
per-trial true parameter errors.  The noise-free-sensor arm is a diagnostic
control for that same policy; it is not an upper bound on noisy performance
and is not a claim of perfect knowledge of the plant.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from ..kernel import Law, Params, light
from ..trajectory import NoRadialTurn, Stow, encounter, initial, reverse_shoot, to_turn

HERE = Path(__file__).parent
Z = 1.959963984540054
TARGETS = (5.20, 5.01)
SEEDS = {"discovery": 2403, "validation_holdout": 2404}
N_TRIALS = 24
MODES = ("open_loop", "noisy_feedback", "noiseless_feedback")
STEER_R = 5.01
STAR = "akeson2021"

SIGMA = {
    "light_scale": 0.01,
    "speed": 5e-4,
    "aim_R": 0.002,
    "mass": 0.01,
    "radius": 0.005,
    "attitude_deg": 0.5,
    "sensor_pos_rel": 1e-5,
    "sensor_vel_rel": 1e-5,
    "sensor_acc_rel": 0.02,
    "latency_s": 0.1,
    "stow_timing_s": 0.05,
    "ramp_timing_s": 0.02,
}

MODE_DEFINITIONS = {
    "open_loop": "nominal model and nominal initial state; no sensor update",
    "noisy_feedback": "same policy using noisy state and radial-acceleration readings",
    "noiseless_feedback": (
        "same policy using noise-free sensor readings; a diagnostic control "
        "for this policy, not an upper bound on noisy performance and not "
        "perfect knowledge of the plant"
    ),
}


def canonical_json(obj) -> str:
    """Stable canonical JSON used for the experiment hash."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def wilson(successes, n, z=Z):
    """Wilson score interval for a binomial proportion."""
    if n <= 0:
        return [None, None]
    ph = successes / n
    d = 1.0 + z * z / n
    mid = (ph + z * z / (2.0 * n)) / d
    half = z * math.sqrt(ph * (1.0 - ph) / n + z * z / (4.0 * n * n)) / d
    return [float(max(0.0, mid - half)), float(min(1.0, mid + half))]


def base_params():
    """Nominal stellar parameters; a missing star is an error, not a fallback."""
    return Params().star(STAR)


def response_table(p, law):
    """Analytic 9 light_scale x 10 pitch-cap sensitivity table, no trial truth."""
    pitches = np.linspace(30.0, 50.0, 10)
    lights = np.linspace(0.99, 1.01, 9)
    r = p.steer_R * p.R
    pos = np.array([r, 0.0])
    vel = np.array([0.0, 1.2 * math.sqrt(p.mu / r)])
    er = np.array([1.0, 0.0])
    table = np.empty((pitches.size, lights.size))
    for i, pitch in enumerate(pitches):
        for j, ls in enumerate(lights):
            q = replace(p, pitch_deg=float(pitch), light_scale=float(ls))
            try:
                table[i, j] = float(light(q, law, pos, vel).accel[:2] @ er)
            except ValueError:
                table[i, j] = np.nan
    return pitches, lights, table


def command(p_nom, state_meas, a_meas, table, pitches, lights, t_turn_nom, law):
    pos = np.asarray(state_meas[:2], float)
    vel = np.asarray(state_meas[2:], float)
    r = float(np.hypot(*pos))
    if not np.isfinite(r) or r <= 0.0:
        return float(p_nom.pitch_deg), Stow()
    er = pos / r
    try:
        a_nom = float(light(p_nom, law, pos, vel).accel[:2] @ er)
    except ValueError:
        a_nom = 0.0
    ls = float(np.clip(a_meas / a_nom if abs(a_nom) > 1e-30 else 1.0, 0.90, 1.10))
    if abs(ls - 1.0) < 1e-9:
        pitch = float(p_nom.pitch_deg)
    else:
        i_nom = int(np.argmin(np.abs(pitches - p_nom.pitch_deg)))
        target = float(np.interp(1.0, lights, table[i_nom]))
        if not np.isfinite(target):
            pitch = float(p_nom.pitch_deg)
        else:
            vals = np.array([np.interp(ls, lights, table[i])
                             for i in range(pitches.size)])
            vals = np.nan_to_num(vals, nan=np.inf, posinf=np.inf, neginf=-np.inf)
            pitch = float(pitches[int(np.argmin(np.abs(vals - target)))])
    vr = float(pos @ vel / r)
    a_net = -p_nom.mu / r ** 2 + a_meas
    t_est = -vr / a_net if a_net > 1e-12 else t_turn_nom
    delay = float(np.clip(0.05 * (t_est - t_turn_nom) + 0.5 * (ls - 1.0), 0.0, 2.0))
    ramp = float(np.clip(0.5 * (1.0 - ls), 0.0, 2.0))
    return pitch, Stow(delay_s=delay, ramp_s=ramp)


def main():
    law = Law()
    base = base_params()
    nominal = {}
    turn_time = {}
    tables = {}
    for target in TARGETS:
        # Steering always starts at the audited radius; only the stow target
        # moves.  This keeps the vehicle/policy identical across targets.
        p = reverse_shoot(
            replace(base, steer_R=STEER_R), law, stow_R=float(target), rtol=1e-9
        )
        nominal[target] = p
        try:
            turn_time[target] = float(to_turn(p, law, rtol=1e-9)[0])
        except NoRadialTurn:
            # No radial turn for this nominal solution; use the documented
            # zero fallback rather than inventing a turn time.
            turn_time[target] = 0.0
        tables[target] = response_table(p, law)

    config = {
        "version": "mission003-guidance-pilot-v1",
        "star": STAR,
        "steer_R": STEER_R,
        "targets": list(TARGETS),
        "seeds": SEEDS,
        "n_trials": N_TRIALS,
        "modes": list(MODES),
        "mode_definitions": MODE_DEFINITIONS,
        "law": asdict(law),
        "perturbations": {
            "light_scale_sigma": SIGMA["light_scale"],
            "speed_sigma": SIGMA["speed"],
            "aim_sigma_R": SIGMA["aim_R"],
            "mass_sigma": SIGMA["mass"],
            "radius_sigma": SIGMA["radius"],
            "attitude_sigma_deg": SIGMA["attitude_deg"],
            "sensor_pos_rel": SIGMA["sensor_pos_rel"],
            "sensor_vel_rel": SIGMA["sensor_vel_rel"],
            "sensor_acc_sigma": SIGMA["sensor_acc_rel"],
            "latency_sigma_s": SIGMA["latency_s"],
            "stow_timing_sigma_s": SIGMA["stow_timing_s"],
            "ramp_timing_sigma_s": SIGMA["ramp_timing_s"],
        },
        "calibration": "analytic light-force sensitivity table, 9 light_scale x 10 pitch",
        "policy": "one command before closest approach; pitch cap from measured radial acceleration; "
                  "stow delay/ramp from measured radial rate and estimated net radial force",
        "budget": {"planned_encounters": len(MODES) * len(TARGETS) * len(SEEDS) * N_TRIALS,
                   "setup_integrations": 4, "limit": 320},
        "note": "simplified falsification pilot; no per-trial optimization; all modes share the "
                "same policy; true per-trial errors are never passed to the controller",
    }
    h = sha256_text(canonical_json(config))
    ckpt = HERE / f"checkpoint_{h}.jsonl"
    header = {"config": config, "hash": h}
    done = {}
    if ckpt.exists():
        with open(ckpt, encoding="utf-8") as f:
            lines = [line for line in f if line.strip()]
        if not lines:
            raise ValueError(f"{ckpt} is empty")
        stored = json.loads(lines[0])
        if stored.get("hash") != h or stored.get("config") != config:
            raise ValueError(f"{ckpt} holds a different experiment")
        for line in lines[1:]:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                # A crash can leave a partial trailing record; stop at it and
                # let the trial loop regenerate the missing entries.
                break
            done[rec["key"]] = rec
    else:
        with open(ckpt, "w", encoding="utf-8") as f:
            f.write(canonical_json(header) + "\n")
            f.flush()

    for seed_name, seed in SEEDS.items():
        for target_index, target in enumerate(TARGETS):
            target_s = f"{target:.2f}"
            p_nom = nominal[target]
            pitches, lights, table = tables[target]
            t_turn_nom = turn_time[target]
            for trial in range(N_TRIALS):
                rng = np.random.default_rng(
                    np.random.SeedSequence(seed, spawn_key=(target_index, trial))
                )
                light_err = 1.0 + SIGMA["light_scale"] * rng.standard_normal()
                speed_err = 1.0 + SIGMA["speed"] * rng.standard_normal()
                aim_err = SIGMA["aim_R"] * rng.standard_normal()
                mass_err = 1.0 + SIGMA["mass"] * rng.standard_normal()
                radius_err = 1.0 + SIGMA["radius"] * rng.standard_normal()
                attitude_err = SIGMA["attitude_deg"] * rng.standard_normal()
                pos_noise = rng.standard_normal(2)
                vel_noise = rng.standard_normal(2)
                acc_noise = rng.standard_normal()
                latency = SIGMA["latency_s"] * rng.standard_normal()
                stow_err = SIGMA["stow_timing_s"] * rng.standard_normal()
                ramp_err = SIGMA["ramp_timing_s"] * rng.standard_normal()

                # ---- plant truth (never handed to the controller) ----
                true_p = replace(
                    p_nom,
                    speed_pct=p_nom.speed_pct * speed_err,
                    offset=p_nom.offset + aim_err,
                    density_mg_m2=p_nom.density_mg_m2 * mass_err,
                    R_sun=p_nom.R_sun * radius_err,
                    light_scale=light_err,
                    pitch_deg=p_nom.pitch_deg,
                )
                y_true = initial(true_p)
                pos_t, vel_t = y_true[:2], y_true[2:]
                r_t = float(np.hypot(*pos_t))
                er_t = pos_t / r_t
                try:
                    a_true = float(light(true_p, law, pos_t, vel_t).accel[:2] @ er_t)
                except ValueError:
                    a_true = 0.0

                y_nom = initial(p_nom)
                pos_0, vel_0 = y_nom[:2], y_nom[2:]
                er_0 = pos_0 / np.hypot(*pos_0)
                try:
                    a_open = float(light(p_nom, law, pos_0, vel_0).accel[:2] @ er_0)
                except ValueError:
                    a_open = 0.0

                # ---- synthetic sensor readings (one noise draw per source) ----
                y_noisy = y_true.copy()
                y_noisy[:2] += SIGMA["sensor_pos_rel"] * r_t * pos_noise
                y_noisy[2:] += (
                    SIGMA["sensor_vel_rel"] * float(np.hypot(*vel_t)) * vel_noise
                )
                a_noisy = a_true + SIGMA["sensor_acc_rel"] * abs(a_true) * acc_noise

                for mode in MODES:
                    key = f"{seed_name}|{target_s}|{trial:02d}|{mode}"
                    if key in done:
                        continue
                    if mode == "open_loop":
                        state_meas, a_meas = y_nom, a_open
                    elif mode == "noisy_feedback":
                        state_meas, a_meas = y_noisy, a_noisy
                    else:  # noiseless_feedback
                        state_meas, a_meas = y_true, a_true
                    pitch_cmd, stow_cmd = command(
                        p_nom, state_meas, a_meas, table, pitches, lights,
                        t_turn_nom, law,
                    )
                    actual_p = replace(true_p, pitch_deg=float(pitch_cmd + attitude_err))
                    stow_actual = Stow(
                        delay_s=max(0.0, stow_cmd.delay_s + latency + stow_err),
                        ramp_s=max(0.0, stow_cmd.ramp_s + ramp_err),
                        residual=0.0,
                    )
                    try:
                        out = encounter(
                            actual_p, law, stow=stow_actual, rtol=1e-9, thermal=True
                        )
                        status = out.get("status", "error")
                    except (ArithmeticError, ValueError) as err:
                        out = {"peak_T_K": None, "sail_min_R": None,
                               "future_min_R": None, "energy_J_kg": None,
                               "reason": f"{type(err).__name__}: {err}"}
                        status = "error:" + type(err).__name__
                    rec = {
                        "key": key, "seed": seed_name, "target": target_s,
                        "trial": trial, "mode": mode, "status": status,
                        "peak_T_K": out.get("peak_T_K"),
                        "sail_min_R": out.get("sail_min_R"),
                        "future_min_R": out.get("future_min_R"),
                        "energy_J_kg": out.get("energy_J_kg"),
                        "pitch_cmd_deg": float(pitch_cmd),
                        "stow_delay_s": float(stow_actual.delay_s),
                        "stow_ramp_s": float(stow_actual.ramp_s),
                    }
                    done[key] = rec
                    with open(ckpt, "a", encoding="utf-8") as f:
                        f.write(json.dumps(rec, sort_keys=True) + "\n")
                        f.flush()

    results = {}
    for seed_name in SEEDS:
        results[seed_name] = {}
        for target in TARGETS:
            target_s = f"{target:.2f}"
            results[seed_name][target_s] = {}
            for mode in MODES:
                rows = [r for r in done.values()
                        if r["seed"] == seed_name and r["target"] == target_s
                        and r["mode"] == mode]
                n = len(rows)
                full = sum(r["status"] == "bound" for r in rows)
                heat = sum(r["status"] == "overheat" for r in rows)
                errors = sum(str(r["status"]).startswith("error") for r in rows)
                lo, hi = wilson(full, n)
                results[seed_name][target_s][mode] = {
                    "n": n, "full_clearance": full, "heat": heat,
                    "errors": errors, "failures": n - full,
                    "wilson95": [lo, hi],
                    "lower_gate_ge_0.95": bool(lo is not None and lo >= 0.95),
                }

    historical = {"note": "existing MC summaries are historical only; not used as evidence here"}
    hist_path = HERE / "mc_summary.json"
    if hist_path.exists():
        try:
            historical = {"path": str(hist_path),
                          "data": json.loads(hist_path.read_text(encoding="utf-8"))}
        except (OSError, ValueError):
            pass

    summary = {
        "model_label": "simplified same-policy sensor-feedback falsification pilot",
        "mode_definitions": MODE_DEFINITIONS,
        "config_hash": h,
        "checkpoint": ckpt.name,
        "budget": config["budget"],
        "historical_mc": historical,
        "results": results,
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return summary


if __name__ == "__main__":
    main()
