"""Necessary-screen gap analysis over astra003 optics.json.

Reads BOTH optics.json stack arrays ("stacks" and "hypothetical_bounds"),
which share one schema, and emits strict JSON.  Every number is a necessary
screen only: no trajectory, capture, or feasibility claim is made.

Audit fixes versus the earlier draft:
  * R, A, T are read ONLY from stack["band"][...] and are required.
  * areal_mass_mg_m2 must carry film, hardware, coating, payload and total
    (no zero defaults); the payload budget subtracts film+hardware+coating
    only, then compares budget >= current payload.
  * R_min uses the required eta/sigma ratio times the ACTUAL total kg/m2 of
    that stack at that target, minus A, halved.
  * Floating comparisons use an explicit relative closure tolerance.
"""

from __future__ import annotations

import json
import math
import os

C = 299792458.0
YEAR_S = 31557600.0
LY_M = C * YEAR_S
M_P = 1.67262192369e-27
SIGMA_SB = 5.670374419e-8
T_REF = 98.165626          # years at D_REF, reference cruise proxy
D_REF = 4.344              # light years, reference distance proxy
TARGETS = (100, 150, 250, 500)
AREA_M2 = 100000.0
DENSITY_CM3 = 0.1
SLOW_LY = 0.1
REMOVE_FRACTION = 0.99
T_THERM = 450.0
EPS_EMIT = 1.0
REL_TOL = 1e-9
MASS_KEYS = ("film", "hardware", "coating", "payload", "total")
ARRAYS = ("stacks", "hypothetical_bounds")


def _tol(value):
    """Absolute floating tolerance scaled to the magnitude of value."""
    return REL_TOL * max(1.0, abs(float(value)))


def _num(value, label):
    """Accept a real finite number only; reject bools, None, NaN, inf."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("%s must be a real number, got %r" % (label, value))
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("%s must be finite, got %r" % (label, value))
    return value


def _clamp_tiny(value):
    return 0.0 if abs(value) < REL_TOL else value


def beta_for(distance_ly, years):
    beta = _num(distance_ly, "distance_ly") / _num(years, "years")
    if not 0.0 < beta < 1.0:
        raise ValueError("beta out of range: %r" % (beta,))
    return beta


def rapidity(beta):
    return math.atanh(_num(beta, "beta"))


def sr_energy_per_kg(beta):
    beta = _num(beta, "beta")
    gamma = 1.0 / math.sqrt(1.0 - beta * beta)
    return (gamma - 1.0) * C * C


def ideal_mass_ratio(beta, exhaust_beta_c):
    exhaust = _num(exhaust_beta_c, "exhaust_beta_c")
    if not 0.0 < exhaust <= 1.0:
        raise ValueError("exhaust_beta_c out of range: %r" % (exhaust,))
    return math.exp(rapidity(beta) / exhaust)


def slowdown_bounds(distance_ly=SLOW_LY, density_cm3=DENSITY_CM3,
                    remove_fraction=REMOVE_FRACTION):
    distance_ly = _num(distance_ly, "distance_ly")
    density_cm3 = _num(density_cm3, "density_cm3")
    remove_fraction = _num(remove_fraction, "remove_fraction")
    if distance_ly <= 0.0 or density_cm3 <= 0.0:
        raise ValueError("distance and density must be positive")
    if not 0.0 < remove_fraction < 1.0:
        raise ValueError("remove_fraction must lie in (0, 1)")
    column_protons_m2 = density_cm3 * 1.0e6 * distance_ly * LY_M
    column_kg_m2 = column_protons_m2 * M_P
    final_fraction = 1.0 - remove_fraction
    area_per_kg = -math.log(final_fraction) / (2.0 * column_kg_m2)
    return {
        "distance_ly": distance_ly,
        "proton_density_cm3": density_cm3,
        "remove_fraction": remove_fraction,
        "final_speed_fraction": final_fraction,
        "swept_column_protons_m2": column_protons_m2,
        "swept_column_kg_m2": column_kg_m2,
        "effective_area_per_kg_m2_per_kg": area_per_kg,
        "drag_law": "ideal 2mv reflection, d(v)/dx = -k*v",
        "limitation": "only slows; no capture, fields, or plasma model",
    }


def thermal_absorptance_limit(flux_w_m2, temp_K=T_THERM, emissivity=EPS_EMIT,
                              two_sided=True):
    """Max absorptance radiating balance-limited at temp_K (no None returns)."""
    flux = _num(flux_w_m2, "flux_W_m2")
    temp = _num(temp_K, "temp_K")
    emissivity = _num(emissivity, "emissivity")
    if flux <= 0.0:
        raise ValueError("flux_W_m2 must be positive, got %r" % (flux,))
    if temp <= 0.0 or emissivity <= 0.0:
        raise ValueError("temp_K and emissivity must be positive")
    sides = 2.0 if two_sided else 1.0
    return sides * emissivity * SIGMA_SB * temp ** 4 / flux


def stack_band(stack):
    """Required R, A, T from stack['band'] (audit: no top-level fallback)."""
    band = stack["band"]
    R = _num(band["R"], "band.R")
    A = _clamp_tiny(_num(band["A"], "band.A"))
    T = _clamp_tiny(_num(band["T"], "band.T"))
    for label, value in (("R", R), ("A", A), ("T", T)):
        if value < 0.0 or value > 1.0:
            raise ValueError("band.%s outside [0, 1]: %r" % (label, value))
    closure_error = R + A + T - 1.0
    if abs(closure_error) > REL_TOL:
        raise ValueError("band closure R+A+T != 1: error %r" % (closure_error,))
    return R, A, T, closure_error


def stack_masses_mg_m2(stack):
    """Required areal masses; payload is part of the total, not a default."""
    am = stack["areal_mass_mg_m2"]
    masses = {key: _num(am[key], "areal_mass_mg_m2." + key) for key in MASS_KEYS}
    for key, value in masses.items():
        if value < 0.0:
            raise ValueError("areal_mass_mg_m2.%s negative: %r" % (key, value))
    no_payload = masses["film"] + masses["hardware"] + masses["coating"]
    closure_error = no_payload + masses["payload"] - masses["total"]
    if abs(closure_error) > _tol(masses["total"]):
        raise ValueError(
            "areal mass closure film+hardware+coating+payload != total: %r"
            % (closure_error,))
    masses["film_hardware_coating"] = no_payload
    masses["closure_error"] = closure_error
    return masses


def stack_flux(stack):
    """Required flux at 5 R_star from the temperature block."""
    t_block = stack["temperature_K_at_5R"]
    flux = _num(t_block["flux_W_m2"], "temperature_K_at_5R.flux_W_m2")
    if flux <= 0.0:
        raise ValueError("flux_W_m2 must be positive, got %r" % (flux,))
    return flux


def optical_stack_screen(stack, target_years, eta_nom, sigma_nom_mg_m2):
    years = _num(target_years, "target_years")
    eta_nom = _num(eta_nom, "nominal force_efficiency")
    sigma_nom_mg_m2 = _num(sigma_nom_mg_m2, "nominal areal_mass_mg_m2")
    if years <= 0.0 or eta_nom <= 0.0 or sigma_nom_mg_m2 <= 0.0:
        raise ValueError("target years and nominal values must be positive")

    R, A, T, band_closure = stack_band(stack)
    masses = stack_masses_mg_m2(stack)
    total_mg = masses["total"]
    no_payload_mg = masses["film_hardware_coating"]
    flux = stack_flux(stack)

    scale = (T_REF / years) ** 2
    eta_stack = 2.0 * R + A
    eta_required = eta_nom * scale
    ratio_required = eta_nom / (sigma_nom_mg_m2 * 1.0e-6) * scale  # m2/kg
    sigma_max_mg = eta_stack / ratio_required * 1.0e6

    payload_budget_g = (sigma_max_mg - no_payload_mg) * AREA_M2 / 1000.0
    payload_current_g = masses["payload"] * AREA_M2 / 1000.0
    budget_ok = payload_budget_g >= payload_current_g - _tol(payload_current_g)

    total_kg_m2 = total_mg * 1.0e-6
    r_min = (ratio_required * total_kg_m2 - A) / 2.0
    r_min = max(0.0, r_min)
    r_cap = 1.0 - A
    reflectivity_ok = (R >= r_min - _tol(r_min)) and (R <= r_cap + _tol(r_cap))

    thermal_limit = thermal_absorptance_limit(flux, T_THERM, EPS_EMIT, True)
    thermal_ok = A <= thermal_limit + REL_TOL

    joint = bool(budget_ok and reflectivity_ok and thermal_ok)
    return {
        "R": R,
        "A": A,
        "T": T,
        "band_closure_error": band_closure,
        "normal_force_efficiency_2R_plus_A": eta_stack,
        "areal_mass_mg_m2": masses,
        "flux_W_m2": flux,
        "flux_scale_vs_reference": scale,
        "eta_required_at_nominal_sigma": eta_required,
        "eta_over_sigma_required_m2_per_kg": ratio_required,
        "max_allowable_areal_mass_mg_m2": sigma_max_mg,
        "payload_budget_g_at_100000m2": payload_budget_g,
        "payload_current_g_at_100000m2": payload_current_g,
        "payload_budget_covers_current": bool(budget_ok),
        "R_min_from_required_ratio_times_actual_total": r_min,
        "R_max_1_minus_A": r_cap,
        "R_margin_over_R_min": R - r_min,
        "reflectivity_screen_pass": bool(reflectivity_ok),
        "thermal_absorptance_limit_450K_eps1_two_sided": thermal_limit,
        "thermal_screen_pass": bool(thermal_ok),
        "joint_necessary_screen_pass": joint,
        "claim": "necessary_screen_only_no_trajectory_or_feasibility_claim",
    }


def _base_stack(stack, index):
    R, A, T, closure = stack_band(stack)
    return {
        "name": str(stack["name"]) if "name" in stack else "stack_%d" % index,
        "R": R,
        "A": A,
        "T": T,
        "band_closure_error": closure,
        "normal_force_efficiency_2R_plus_A": 2.0 * R + A,
        "areal_mass_mg_m2": stack_masses_mg_m2(stack),
        "flux_W_m2": stack_flux(stack),
        "temperature_K_at_5R_eps_1p0": _num(
            stack["temperature_K_at_5R"]["eps_1.0"],
            "temperature_K_at_5R.eps_1.0"),
    }


def _target_block(optics, eta_nom, sigma_nom_mg_m2):
    targets = {}
    for years in TARGETS:
        beta = beta_for(D_REF, years)
        targets[str(years)] = {
            "target_years": float(years),
            "required_cruise_speed_lower_bound_beta": beta,
            "required_cruise_speed_lower_bound_c": beta,
            "required_cruise_speed_lower_bound_m_s": beta * C,
            "rapidity": rapidity(beta),
            "gamma_minus_1": 1.0 / math.sqrt(1.0 - beta * beta) - 1.0,
            "sr_energy_j_per_kg": sr_energy_per_kg(beta),
            "ideal_mass_ratio_exhaust_0.03c": ideal_mass_ratio(beta, 0.03),
            "ideal_mass_ratio_exhaust_0.1c": ideal_mass_ratio(beta, 0.1),
            "eta_required_at_nominal_sigma": eta_nom * (T_REF / years) ** 2,
            "sigma_max_at_nominal_eta_mg_m2": sigma_nom_mg_m2 / (T_REF / years) ** 2,
        }
    return targets


def _array_screens(stacks, eta_nom, sigma_nom_mg_m2):
    screens = {}
    for years in TARGETS:
        scale = (T_REF / years) ** 2
        ratio_required = eta_nom / (sigma_nom_mg_m2 * 1.0e-6) * scale
        per_stack = {}
        for index, stack in enumerate(stacks):
            name = str(stack["name"]) if "name" in stack else "stack_%d" % index
            if name in per_stack:
                raise ValueError("duplicate stack name: %r" % (name,))
            per_stack[name] = optical_stack_screen(
                stack, years, eta_nom, sigma_nom_mg_m2)
        count = lambda key: sum(
            1 for screen in per_stack.values() if screen[key])
        screens[str(years)] = {
            "eta_required_at_nominal_sigma": eta_nom * scale,
            "eta_over_sigma_required_m2_per_kg": ratio_required,
            "sigma_max_at_nominal_eta_mg_m2": eta_nom / ratio_required * 1.0e6,
            "stacks": per_stack,
            "counts": {
                "total_stacks": len(per_stack),
                "payload_budget_ok": count("payload_budget_covers_current"),
                "reflectivity_ok": count("reflectivity_screen_pass"),
                "thermal_ok": count("thermal_screen_pass"),
                "joint_ok": count("joint_necessary_screen_pass"),
            },
        }
    return screens


def evaluate(optics):
    """Evaluate both optics.json arrays; returns the JSON-ready report dict."""
    nominal = optics["nominal_atlas"]
    eta_nom = _num(nominal["force_efficiency"], "nominal.force_efficiency")
    sigma_nom_mg_m2 = _num(nominal["areal_mass_mg_m2"],
                           "nominal.areal_mass_mg_m2")
    if eta_nom <= 0.0 or sigma_nom_mg_m2 <= 0.0:
        raise ValueError("nominal force efficiency and areal mass must be > 0")

    arrays = {}
    for array_name in ARRAYS:
        stacks = optics[array_name]
        if not isinstance(stacks, list) or not stacks:
            raise ValueError("%s must be a non-empty list" % (array_name,))
        arrays[array_name] = {
            "stacks": [_base_stack(stack, i) for i, stack in enumerate(stacks)],
            "screens": _array_screens(stacks, eta_nom, sigma_nom_mg_m2),
        }

    checks = optics["checks"]
    return {
        "meta": {
            "module": "atlas/evidence/astra003/gaps.py",
            "source_file": "atlas/evidence/astra003/optics.json",
            "reference_distance_ly_proxy": D_REF,
            "ideal_reference_years": T_REF,
            "target_years": list(TARGETS),
            "stack_arrays_evaluated": list(ARRAYS),
            "payload_area_m2": AREA_M2,
            "relative_closure_tolerance": REL_TOL,
            "optics_checks": {
                "max_closure_error": checks["max_closure_error"],
                "passivity_tolerance": checks["passivity_tolerance"],
            },
            "nominal_force_efficiency": eta_nom,
            "nominal_areal_mass_mg_m2": sigma_nom_mg_m2,
            "strict_stdout_json": True,
            "deterministic": True,
            "single_threaded": True,
            "no_trajectory_or_feasibility_claim": True,
        },
        "targets": _target_block(optics, eta_nom, sigma_nom_mg_m2),
        "arrays": arrays,
        "hypothetical_bounds_physics": {
            "interstellar_slowdown": slowdown_bounds(),
            "note": "optimistic kinematics and ideal momentum/energy bounds only",
        },
        "assumptions_and_limitations": {
            "photogravity": "Optimistic photon-pressure proxy; ignores beam profile, pointing, dust, photon recycling, and photogravitational capture.",
            "hybrid": "No hybrid sail/propulsion coupling is modeled; separate bounds are not additive and do not validate a combined system.",
            "propulsion": "Ideal relativistic-rocket mass ratios only; no staging, radiators, tankage, beamed power, or exhaust collimation.",
            "payload_budget": "Budget subtracts film+hardware+coating only and is compared with the stack payload; it is not a system mass budget.",
            "thermal": "Two-sided grey-body radiative balance at 450 K with unit emissivity; no conduction, sublimation, or transient heating.",
            "reflectivity": "R_min applies the required eta/sigma ratio to the actual total areal mass of that stack at that target.",
            "overall": "These are necessary-screen and hypothetical bounds, not trajectory simulations or feasibility claims.",
        },
    }


def load_optics(path=None):
    here = os.path.dirname(os.path.abspath(__file__))
    path = path or os.path.join(here, "optics.json")
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def main(argv=None):
    report = evaluate(load_optics())
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
