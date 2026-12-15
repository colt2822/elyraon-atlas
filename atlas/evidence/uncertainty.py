"""Sensitivity, failure boundaries, seeded Monte Carlo and a guidance upper bound."""
import json
import os
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

from .kernel import Law
from .report import sha256
from .trajectory import NoRadialTurn, elements, encounter, to_turn

FAST = 1e-10


def outcome(p, law=Law(), rtol=FAST):
    return encounter(p, law, rtol=rtol, thermal=False)


def sensitivity(p, law=Law(), step=1e-5):
    """d(turn radius in R) and d(energy) for a +1 % change in each input (central difference)."""
    out = {}
    for name in ("light_scale", "M_sun", "density_mg_m2", "speed_pct", "offset", "pitch_deg"):
        x = getattr(p, name)
        lo, hi = (encounter(replace(p, **{name: x * (1 + s * step)}), law, thermal=False) for s in (-1, 1))
        scale = 0.01 / (2 * step)
        out[name] = dict(turn_R=(hi["turn_R"] - lo["turn_R"]) * scale,
                         energy_J_kg=(hi["energy_J_kg"] - lo["energy_J_kg"]) * scale)
    return out


def boundaries(p, law=Law(), span=0.03, step=2.5e-4):
    """The capture window contiguous with light_scale = 1, plus any separate capture regions.

    Capture means bound and never inside 5 R. The set is not one interval, so a root finder
    given wide brackets can jump to another region; walk outwards from nominal instead.
    """
    def margin(s):
        o = outcome(replace(p, light_scale=s), law, 1e-12)
        clear = min(o["sail_min_R"], o["future_min_R"]) - 5 + 1e-7      # on the limit counts
        # positive inside the capture set; energy scaled to be comparable with radii
        return min(clear, -o["energy_J_kg"] / 1e9)

    if margin(1.0) <= 0:
        return dict(light_scale_low=None, light_scale_high=None, window_percent=0.0, other_regions=[])

    def edge(sign):
        x = 1.0
        while abs(x - 1) < span:
            y = x + sign * step
            if margin(y) <= 0:
                return brentq(margin, min(x, y), max(x, y), xtol=1e-12)
            x = y
        raise ArithmeticError("window wider than the search span")

    low, high = edge(-1), edge(1)
    others, start = [], None
    for x in np.arange(1 - span, 1 + span + 1e-12, 2 * step):
        inside = margin(x) > 0 and not low - 1e-9 <= x <= high + 1e-9
        if inside and start is None:
            start = last = x
        elif inside:
            last = x
        elif start is not None:
            others.append([float(start), float(last)])
            start = None
    if start is not None:
        others.append([float(start), float(last)])
    return dict(light_scale_low=float(low), light_scale_high=float(high),
                window_percent=float((high - low) * 100), other_regions=others)


def stow_limits(p, law=Law()):
    """Longest full-sail delay and longest linear stow that still clear 5 R."""
    from .trajectory import Stow
    turn = to_turn(p, law, 1e-12)

    def margin(stow):
        o = encounter(p, law, stow, rtol=1e-12, thermal=False, turn=turn)
        return min(o["sail_min_R"], o["future_min_R"]) - 5 + 1e-7

    return dict(max_delay_s=float(brentq(lambda t: margin(Stow(delay_s=t)), 1e-3, 4, xtol=1e-6)),
                max_linear_stow_s=float(brentq(lambda t: margin(Stow(ramp_s=t)), 1e-2, 10, xtol=1e-6)))


def wilson(successes, n, z=1.959963984540054):
    """95 % Wilson score interval for a binomial proportion."""
    if n <= 0:
        raise ValueError("no samples")
    ph = successes / n
    d = 1 + z * z / n
    mid = (ph + z * z / (2 * n)) / d
    half = z * np.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return float(max(0.0, mid - half)), float(min(1.0, mid + half))


SIGMA_KEYS = ("light_scale", "M_sun", "R_sun", "density_mg_m2", "speed_pct", "offset", "pitch_deg")


def draw(p, sigmas, rng):
    """Gaussian perturbations. Relative sigma for all keys except offset (R) and pitch (deg)."""
    change = {}
    for key in SIGMA_KEYS:
        z = rng.standard_normal()            # always consumed, so streams stay comparable
        s = sigmas.get(key, 0.0)
        if s:
            x = getattr(p, key)
            change[key] = x + s * z if key in ("offset", "pitch_deg") else x * (1 + s * z)
    return replace(p, **change)


def monte_carlo(p, sigmas, n, seed, path, law=Law(), chunk=50):
    """Resumable and interruptible: one JSON line per finished chunk, seeded per chunk."""
    here = Path(__file__).parent
    physics = sha256(b"".join((here / f).read_bytes() for f in ("kernel.py", "trajectory.py", "constants.py")))
    header = dict(params=asdict(p), sigmas=sigmas, seed=seed, chunk=chunk, law=asdict(law), rtol=FAST,
                  physics_sha256=physics)
    done = {}
    if os.path.exists(path):
        with open(path) as f:
            lines = [json.loads(line) for line in f]
        if lines and lines[0] != json.loads(json.dumps(header)):
            raise ValueError(f"{path} holds a different experiment; refusing to mix")
        done = {r["chunk"]: r for r in lines[1:]}
    else:
        with open(path, "w") as f:
            f.write(json.dumps(header) + "\n")
    for i in range((n + chunk - 1) // chunk):
        if i in done:
            continue
        rng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(i,)))
        counts = {}
        for _ in range(chunk):
            try:
                s = outcome(draw(p, sigmas, rng), law)["status"]
            except (ArithmeticError, ValueError) as err:
                s = "error:" + type(err).__name__
            counts[s] = counts.get(s, 0) + 1
        done[i] = dict(chunk=i, n=chunk, counts=counts)
        with open(path, "a") as f:
            f.write(json.dumps(done[i]) + "\n")
    total, counts = 0, {}
    for r in done.values():
        total += r["n"]
        for key, v in r["counts"].items():
            counts[key] = counts.get(key, 0) + v
    good = counts.get("bound", 0)
    return dict(samples=total, seed=seed, sigmas=sigmas, counts=counts,
                capture_probability=good / total, wilson95=wilson(good, total))


def guidance_bound(p, law=Law(), pitches=np.arange(30, 50.01, 0.25), samples=4000):
    """Perfect-information rescue search for a perturbed encounter.

    For each constant pitch cap on the grid, try stowing instantly at any grid time from 60 s
    before the radial turn to 3 s after it, with the entry state unchanged. Perfect knowledge
    makes this optimistic for those two controls. It can find a solution but cannot prove that
    none exists, and it says nothing about time-varying pitch. Without a solution, the best
    margin (periapsis or lowest radius minus 5, in R, over bound stow times) is returned.
    """
    best, margin = None, -np.inf
    for pitch in pitches:
        q = replace(p, pitch_deg=float(pitch))
        try:
            t0, y0, legs = to_turn(q, law, FAST)
        except NoRadialTurn:
            continue
        from .trajectory import _solve, rhs
        after = _solve(rhs(q, law), t0, t0 + 3.0, y0, FAST)
        grid = np.linspace(max(0.0, t0 - 60), t0 + 3, samples)
        states = []
        for t in grid:
            leg = after if t > t0 else next(s for s in legs if t <= s.t[-1])
            states.append(leg.sol(t))
        lowest = np.minimum.accumulate([np.hypot(*s[:2]) for s in states]) / q.R
        ok = []
        for t, y, low in zip(grid, states, lowest):
            o = elements(q, y)
            if o["energy_J_kg"] < 0:
                margin = max(margin, min(o["periapsis_R"], low) - 5)
            ok.append(o["energy_J_kg"] < 0 and min(o["periapsis_R"], low) >= 5 - 1e-6)
        if any(ok):
            width = sum(ok) * (grid[1] - grid[0])
            if best is None or width > best["stow_window_s"]:
                idx = np.flatnonzero(ok)
                best = dict(pitch_deg=float(pitch), stow_window_s=float(width),
                            earliest_s=float(grid[idx[0]] - t0), latest_s=float(grid[idx[-1]] - t0))
    return best or dict(solution=None, best_margin_R=None if margin == -np.inf else float(margin))
