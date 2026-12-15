"""Detectors that try to break a candidate capture."""
from dataclasses import replace

import numpy as np

from . import constants as k
from .kernel import C, Law, Params, light, temperature
from .trajectory import NoRadialTurn, Stow, encounter, rk4_turn, to_turn, elements


def brief(o):
    keys = ("status", "turn_R", "energy_J_kg", "sail_min_R", "future_min_R", "period_d", "v_inf_kms")
    return {x: o[x] for x in keys if x in o}


def numerical_artifacts(p, law=Law()):
    """Does the outcome depend on tolerance, quadrature, force algebra or integrator?"""
    runs = {f"rtol={t:g}": encounter(p, law, rtol=t, thermal=False) for t in (1e-9, 1e-11, 1e-13)}
    for name, other in (("quad 8x16", Law("quad")), ("quad 16x32", Law("quad", 16, 32)),
                        ("balance", Law("balance"))):
        runs[name] = encounter(p, other, thermal=False)
    out = {n: brief(o) for n, o in runs.items()}
    ref = out["rtol=1e-13"]
    conv = []
    for eta in (0.04, 0.02, 0.01):
        t, y, res = rk4_turn(p, law, eta)
        e = elements(p, y)
        conv.append(dict(eta=eta, turn_R=e["r_off_R"], energy_J_kg=e["energy_J_kg"], work_residual=res))
    spread = max(abs(o["turn_R"] / ref["turn_R"] - 1) for o in out.values())
    rk_err = abs(conv[-1]["turn_R"] / ref["turn_R"] - 1)
    order = float(np.log2(abs(conv[0]["turn_R"] - conv[1]["turn_R"]) /
                          max(abs(conv[1]["turn_R"] - conv[2]["turn_R"]), 1e-300)))
    return dict(runs=out, rk4=conv, rk4_observed_order=order, turn_R_relative_spread=spread,
                rk4_relative_error=rk_err, outcome_flips=len({o["status"] for o in out.values()}) > 1,
                converged=bool(spread < 1e-7 and rk_err < 1e-7))


def model_variants(p):
    """Change one assumption at a time and keep the launch state fixed."""
    cases = {"baseline": (p, Law(), Stow())}
    for name in ("static", "first_order", "point", "limb"):
        cases[f"law:{name}"] = (p, Law(name), Stow())
    for name in ("kervella2017", "akeson2021"):
        cases[f"star:{name}"] = (p.star(name), Law(), Stow())
    for x in (-0.01, -0.001, 0.001, 0.01):
        cases[f"light force {x:+.1%}"] = (replace(p, light_scale=1 + x), Law(), Stow())
    for x in (-0.01, 0.01):
        cases[f"areal density {x:+.0%}"] = (replace(p, density_mg_m2=p.density_mg_m2 * (1 + x)), Law(), Stow())
    cases["lit from 5000 R"] = (replace(p, start_R=5000.0), Law(), Stow())
    cases["stow over 1.5 s"] = (p, Law(), Stow(ramp_s=1.5))
    cases["stow over 5 s"] = (p, Law(), Stow(ramp_s=5.0))
    out = {}
    for name, (q, law, stow) in cases.items():
        out[name] = brief(encounter(q, law, stow, rtol=1e-10, thermal=False))
    return out


def physical_violations(p, law=Law(), rtol=1e-11):
    """Impossible states along the flown path."""
    found = []
    try:
        _, _, legs = to_turn(p, law, rtol)
    except NoRadialTurn as err:
        return [f"no radial turn: {err}"]
    worst_energy = 0.0
    for s in legs:
        for t in np.linspace(s.t[0], s.t[-1], 40):
            y = s.sol(t)
            f = light(p, Law("balance"), y[:2], y[2:])
            v = np.array([y[2], y[3], 0.0])
            if np.linalg.norm(v) >= C:
                found.append("superluminal")
            if np.hypot(*y[:2]) <= p.R:
                found.append("inside star")
            if f.min_cos <= 0:
                found.append("both faces lit: closed forms invalid")
            worst_energy = max(worst_energy, abs(f.power - f.force @ v) / (np.linalg.norm(f.force) * C))
    if worst_energy > 1e-10:
        found.append(f"energy-momentum mismatch {worst_energy:.1e}")
    return sorted(set(found))


def force_path_agreement(samples=400, seed=7):
    """Largest relative differences between the three relativistic formulations."""
    rng = np.random.default_rng(seed)
    worst = dict(tensor_vs_quad=0.0, balance_vs_quad=0.0, energy_momentum=0.0, absorbed=0.0)
    used = 0
    for _ in range(samples):
        p = Params(absorption=rng.uniform(0, 1))
        r = p.R * 10 ** rng.uniform(0.4, 2.7)
        th, ph = rng.uniform(0, 2 * np.pi, 2)
        v = rng.uniform(0, 0.3) * C * np.array([np.cos(ph), np.sin(ph)])
        pos = r * np.array([np.cos(th), np.sin(th)])
        try:
            q, t, b = [light(p, Law(n, 16, 32), pos, v) for n in ("quad", "tensor", "balance")]
        except ValueError:
            continue
        if q.min_cos <= 0:
            continue
        used += 1
        size = np.linalg.norm(q.force)
        for key, value in (("tensor_vs_quad", np.linalg.norm(t.force - q.force) / size),
                           ("balance_vs_quad", np.linalg.norm(b.force - q.force) / size),
                           ("energy_momentum", abs(b.power - b.force[:2] @ v) / (size * C)),
                           ("absorbed", abs(b.absorbed / q.absorbed - 1))):
            worst[key] = max(worst[key], float(value))
    return dict(states=used, seed=seed, **worst)


def material_check(p):
    """Compare the assumed optics with what this areal density can be made of.

    Only judged near graphene's areal density (<= 2 mg/m2); heavier sails could use films this
    check knows nothing about, and are reported as not contradicted.
    Heller, Hippke & Kervella 2017 sec. 2.1 give 76 g graphene, 9 g skeleton plus reflective
    coating and 1 g payload over 1e5 m2, so any coating has at most 0.09 mg/m2.
    """
    cell = np.sqrt(3) / 2 * (2.461e-10) ** 2                     # graphene unit cell, 2 atoms
    layer = 2 * 12.011 * 1.66053907e-27 / cell * 1e6             # mg/m2
    layers = p.density_mg_m2 / layer
    n = max(1, int(np.ceil(layers)))                             # rounded up, favouring the sail
    reflect = n * k.GRAPHENE["reflectance_max"]
    absorb = 1 - (1 - k.GRAPHENE["absorption"]) ** n
    assumed_R = 1 - p.absorption
    ratio = (2 * reflect + absorb) / (2 * assumed_R + p.absorption)   # momentum per incident photon
    flux = p.L / (4 * np.pi * (5 * p.R) ** 2)
    near_graphene = p.density_mg_m2 <= 2
    return dict(
        judged=bool(near_graphene), graphene_layer_mg_m2=float(layer), layers_at_this_density=float(layers),
        assumed_reflectance=assumed_R, graphene_reflectance_upper=reflect,
        assumed_absorption=p.absorption, graphene_absorption=absorb,
        light_force_fraction_of_assumed=float(ratio),
        temperature_at_5R_K_if_emissivity_0p8=float(temperature(p, absorb * flux * p.area)),
        temperature_at_5R_K_if_grey=float((flux / (2 * k.SIGMA_SB.value)) ** 0.25),
        coating_budget_mg_m2=0.09, aluminium_thickness_for_budget_nm=0.09e-6 / 2700 * 1e9,
        contradicts=bool(near_graphene and assumed_R > 10 * reflect), source=k.GRAPHENE["source"])


def extrapolations(p):
    out = []
    if p.density_mg_m2 < 100 and p.absorption < 1e-3 and p.area > 1:
        out.append("sail optics at this areal density have no demonstrated material")
    if p.area >= 1e4:
        out.append("no free-flying sail of this size exists; shape is assumed rigid and flat")
    out.append("instant, total stow has no mechanism model")
    out.append("steering assumes exact onboard knowledge of the radial direction and distance")
    return out
