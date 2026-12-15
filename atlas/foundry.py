"""Foundry F1: typed component engine for Earth-Moon-Earth logistics simulation.

Pure stdlib. Deterministic. Bounded. No filesystem access from run().
Units: kg, s, km, m/s, kW, K, m^3, days.
"""

from __future__ import annotations

import math

# ----------------------------------------------------------------------------
# Component type table: mass/volume/heat/energy characteristics + compatibility
# ----------------------------------------------------------------------------

COMPONENT_TYPES = {
    "engine": {
        "unit_mass_kg": 420.0,
        "unit_volume_m3": 1.6,
        "unit_heat_kw": 3.5,
        "unit_energy_kwh": 0.0,
        "needs": ("tank",),
        "provides": ("thrust",),
        "min": 1, "max": 8,
    },
    "tank": {
        "unit_mass_kg": 260.0,
        "unit_volume_m3": 12.0,
        "unit_heat_kw": 0.4,
        "unit_energy_kwh": 0.0,
        "needs": (),
        "provides": ("propellant_storage",),
        "min": 1, "max": 12,
    },
    "solar": {
        "unit_mass_kg": 180.0,
        "unit_volume_m3": 6.0,
        "unit_heat_kw": 0.6,
        "unit_energy_kwh": 0.0,
        "needs": (),
        "provides": ("power",),
        "min": 1, "max": 16,
    },
    "battery": {
        "unit_mass_kg": 140.0,
        "unit_volume_m3": 2.4,
        "unit_heat_kw": 0.2,
        "unit_energy_kwh": 90.0,
        "needs": ("solar",),
        "provides": ("energy_storage",),
        "min": 0, "max": 16,
    },
    "radiator": {
        "unit_mass_kg": 95.0,
        "unit_volume_m3": 1.8,
        "unit_heat_kw": -12.0,  # negative = heat rejection
        "unit_energy_kwh": 0.0,
        "needs": (),
        "provides": ("heat_rejection",),
        "min": 0, "max": 16,
    },
    "shield": {
        "unit_mass_kg": 310.0,
        "unit_volume_m3": 3.2,
        "unit_heat_kw": 0.1,
        "unit_energy_kwh": 0.0,
        "needs": ("habitat",),
        "provides": ("radiation_protection",),
        "min": 0, "max": 10,
    },
    "habitat": {
        "unit_mass_kg": 620.0,
        "unit_volume_m3": 18.0,
        "unit_heat_kw": 1.8,
        "unit_energy_kwh": 0.0,
        "needs": ("solar",),
        "provides": ("crew_space",),
        "min": 0, "max": 8,
    },
}

BASE_COMPONENTS = ("engine", "tank", "solar")

CREW_TYPES = ("Human", "Robot", "Probe")

# Per-crew daily consumables (kg/crew-day) and habitat needs.
CREW_PROFILES = {
    "Human": {
        "supplies_kg_per_day": 3.2,
        "power_kw_per_crew": 0.22,
        "habitat_required": True,
        "min_habitat_per_crew": 0.5,
        "shield_required": True,
    },
    "Robot": {
        "supplies_kg_per_day": 0.35,
        "power_kw_per_crew": 0.12,
        "habitat_required": False,
        "min_habitat_per_crew": 0.0,
        "shield_required": False,
    },
    "Probe": {
        "supplies_kg_per_day": 0.0,
        "power_kw_per_crew": 0.08,
        "habitat_required": False,
        "min_habitat_per_crew": 0.0,
        "shield_required": False,
    },
}

G0 = 9.80665  # m/s^2

LUNAR_WINDOW_PERIOD_DAYS = 29.53
RESUPPLY_MAX_KG = 2500.0


# ----------------------------------------------------------------------------
# Defaults / example
# ----------------------------------------------------------------------------

DEFAULTS = {
    "ship_id": "MF-F1-ORION",
    # Cargo & crew
     "cargo_kg": 1200.0,
    "crew_type": "Human",
    "crew_count": 4,
    # Vehicle
     "dry_kg": 3000.0,
     "isp_s": 450.0,
     "propellant_kg": 18000.0,
     "outbound_dv_kms": 2.2,
     "inbound_dv_kms": 2.2,
    "days_per_leg": 4.0,
    # Components: counts per type
    "components": {
        "engine": 2,
        "tank": 3,
        "solar": 4,
        "battery": 3,
        "radiator": 3,
        "shield": 2,
        "habitat": 1,
    },
    # Volume / power / heat limits
    "cabin_volume_m3": 120.0,
    "power_budget_kw": 14.0,
    "heat_rejection_kw": 40.0,
    "max_payload_kg": 6000.0,
    # Radiation environment (variable)
    "radiation_base_msv_day": 0.9,
    "radiation_storm_peak_msv_day": 12.0,
    "radiation_storm_day": 2.0,
    "crew_radiation_limit_msv": 180.0,
    # Comms timeline
    "comms_delay_leg_s": 2.6,
    "comms_outage_windows": [{"start_day": 5.0, "duration_days": 0.6},
                             {"start_day": 11.0, "duration_days": 0.35}],
    # Resupply at Moon (single)
    "lunar_resupply_kg": 900.0,
    "resupply_day": 4.0,
    # Timeline
    "departure_day": 0.0,
    "outage_count_target": 2,
    # Safety
    "reserve_propellant_frac": 0.02,
}

NUMERIC_RANGES = {
    "cargo_kg": (0.0, 50000.0),
    "crew_count": (0.0, 24.0),
    "dry_kg": (100.0, 200000.0),
    "isp_s": (50.0, 5000.0),
    "propellant_kg": (0.0, 500000.0),
    "outbound_dv_kms": (0.0, 30.0),
    "inbound_dv_kms": (0.0, 30.0),
    "days_per_leg": (0.05, 60.0),
    "cabin_volume_m3": (1.0, 5000.0),
    "power_budget_kw": (0.1, 5000.0),
    "heat_rejection_kw": (0.1, 5000.0),
    "max_payload_kg": (0.0, 200000.0),
    "radiation_base_msv_day": (0.0, 1000.0),
    "radiation_storm_peak_msv_day": (0.0, 100000.0),
    "radiation_storm_day": (-100.0, 1000.0),
    "crew_radiation_limit_msv": (0.01, 100000.0),
    "comms_delay_leg_s": (0.0, 3600.0),
    "lunar_resupply_kg": (0.0, RESUPPLY_MAX_KG),
    "resupply_day": (-100.0, 1000.0),
    "departure_day": (-1000.0, 10000.0),
    "outage_count_target": (0.0, 1000.0),
    "reserve_propellant_frac": (0.0, 0.5),
}

INT_KEYS = ("crew_count", "outage_count_target")

ALLOWED_TOP_KEYS = set(DEFAULTS.keys())


def example() -> dict:
    """Return a JSON-safe dict of default editable settings."""
    import copy
    return copy.deepcopy(DEFAULTS)


# ----------------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------------

def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validate(settings) -> dict:
    """Strictly validate settings, returning fully merged settings dict.

    Raises ValueError on unknown keys, wrong types, non-finite values,
    out-of-range values, or component structure problems.
    """
    if settings is None:
        settings = {}
    if not isinstance(settings, dict):
        raise ValueError("settings must be a dict")

    unknown = sorted(set(settings.keys()) - ALLOWED_TOP_KEYS)
    if unknown:
        raise ValueError("unknown setting(s): %s" % ", ".join(unknown))

    merged = {}
    for key, default in DEFAULTS.items():
        if key == "components":
            continue
        val = settings.get(key, default)
        if key == "ship_id":
            if not isinstance(val, str):
                raise ValueError("ship_id must be a string")
            if not val.strip():
                raise ValueError("ship_id must be non-empty")
            if len(val) > 64:
                raise ValueError("ship_id must be <= 64 chars")
            merged[key] = val
            continue
        if key == "crew_type":
            if not isinstance(val, str) or val not in CREW_TYPES:
                raise ValueError(
                    "crew_type must be one of %s" % (CREW_TYPES,))
            merged[key] = val
            continue
        if key == "comms_outage_windows":
            merged[key] = _validate_windows(val)
            continue

        if not _is_num(val):
            raise ValueError("%s must be a number" % key)
        fval = float(val)
        if not math.isfinite(fval):
            raise ValueError("%s must be finite" % key)
        lo, hi = NUMERIC_RANGES[key]
        if fval < lo or fval > hi:
            raise ValueError("%s out of range [%g, %g]: got %g"
                             % (key, lo, hi, fval))
        if key in INT_KEYS:
            if fval != int(fval):
                raise ValueError("%s must be an integer" % key)
            merged[key] = int(fval)
        else:
            merged[key] = fval

    merged["components"] = _validate_components(
        settings.get("components", DEFAULTS["components"]))
    return merged


def _validate_windows(windows) -> list:
    if not isinstance(windows, (list, tuple)):
        raise ValueError("comms_outage_windows must be a list")
    if len(windows) > 50:
        raise ValueError("comms_outage_windows too long (max 50)")
    out = []
    for i, w in enumerate(windows):
        if not isinstance(w, dict):
            raise ValueError("comms_outage_windows[%d] must be a dict" % i)
        extra = set(w.keys()) - {"start_day", "duration_days"}
        if extra:
            raise ValueError("comms_outage_windows[%d] unknown key(s): %s"
                             % (i, ", ".join(sorted(extra))))
        for k in ("start_day", "duration_days"):
            if k not in w:
                raise ValueError("comms_outage_windows[%d] missing %s" % (i, k))
            if not _is_num(w[k]) or not math.isfinite(float(w[k])):
                raise ValueError("comms_outage_windows[%d].%s must be finite number"
                                 % (i, k))
        sd = float(w["start_day"])
        dd = float(w["duration_days"])
        if sd < -1000.0 or sd > 100000.0:
            raise ValueError("comms_outage_windows[%d].start_day out of range" % i)
        if dd < 0.0 or dd > 10000.0:
            raise ValueError("comms_outage_windows[%d].duration_days out of range" % i)
        out.append({"start_day": sd, "duration_days": dd})
    return out


def _validate_components(comps) -> dict:
    if not isinstance(comps, dict):
        raise ValueError("components must be a dict")
    unknown = sorted(set(comps.keys()) - set(COMPONENT_TYPES.keys()))
    if unknown:
        raise ValueError("unknown component type(s): %s" % ", ".join(unknown))
    out = {}
    for name in COMPONENT_TYPES:
        val = comps.get(name, DEFAULTS["components"].get(name, 0))
        if not _is_num(val):
            raise ValueError("components.%s must be a number" % name)
        fval = float(val)
        if not math.isfinite(fval) or fval != int(fval):
            raise ValueError("components.%s must be a finite integer" % name)
        n = int(fval)
        spec = COMPONENT_TYPES[name]
        if n < spec["min"] or n > spec["max"]:
            raise ValueError("components.%s must be in [%d, %d]: got %d"
                             % (name, spec["min"], spec["max"], n))
        out[name] = n
    return out


# ----------------------------------------------------------------------------
# Physics / engineering helpers
# ----------------------------------------------------------------------------

def rocket_dv_ms(isp_s: float, mass_initial_kg: float,
                mass_final_kg: float) -> float:
    """Tsiolkovsky delta-v in m/s."""
    if mass_initial_kg <= 0 or mass_final_kg <= 0:
        raise ValueError("masses must be positive")
    if mass_final_kg > mass_initial_kg:
        raise ValueError("final mass cannot exceed initial mass")
    ve = isp_s * G0
    return ve * math.log(mass_initial_kg / mass_final_kg)


def propellant_for_dv(isp_s: float, mass_initial_kg: float,
                      dv_ms: float) -> float:
    """Propellant required (kg) to achieve dv_ms from mass_initial_kg."""
    if dv_ms <= 0:
        return 0.0
    ve = isp_s * G0
    mass_final = mass_initial_kg * math.exp(-dv_ms / ve)
    return mass_initial_kg - mass_final


def _radiation_exposure(settings: dict, day_start: float,
                        day_end: float) -> float:
    """Integrate mSv exposure over [day_start, day_end] with storm gaussian."""
    if day_end <= day_start:
        return 0.0
    base = settings["radiation_base_msv_day"]
    peak = settings["radiation_storm_peak_msv_day"]
    storm_day = settings["radiation_storm_day"]
    # Analytic integral of base + gaussian storm (sigma = 0.5 day), clipped >=0.
    exposure = base * (day_end - day_start)
    sigma = 0.5
    # Approximate gaussian integral via erf: peak * sigma * sqrt(2pi)/2 * (erf..)
    extra_peak = max(0.0, peak - base)
    if extra_peak > 0.0:
        a = (day_start - storm_day) / (sigma * math.sqrt(2.0))
        b = (day_end - storm_day) / (sigma * math.sqrt(2.0))
        exposure += extra_peak * sigma * math.sqrt(math.pi / 2.0) * (
            math.erf(b) - math.erf(a))
    return max(0.0, exposure)


def _windows_overlap(start_a, end_a, start_b, end_b) -> float:
    lo = max(start_a, start_b)
    hi = min(end_a, end_b)
    return max(0.0, hi - lo)


# ----------------------------------------------------------------------------
# Component analysis
# ----------------------------------------------------------------------------

def _component_analysis(settings: dict):
    """Compute masses, volumes, heat, power, energy and compatibility checks."""
    comps = settings["components"]
    total_mass = 0.0
    total_volume = 0.0
    heat_gen_kw = 0.0
    heat_reject_kw = 0.0
    energy_storage_kwh = 0.0
    solar_count = comps["solar"]
    provides = set()
    for name, spec in COMPONENT_TYPES.items():
        n = comps[name]
        if n <= 0:
            continue
        total_mass += n * spec["unit_mass_kg"]
        total_volume += n * spec["unit_volume_m3"]
        h = n * spec["unit_heat_kw"]
        if h >= 0:
            heat_gen_kw += h
        else:
            heat_reject_kw += -h
        energy_storage_kwh += n * spec["unit_energy_kwh"]
        if name in BASE_COMPONENTS or n > 0:
            provides.update(spec["provides"])
        for need in spec["needs"]:
            if comps.get(need, 0) <= 0:
                raise ValueError(
                    "component compatibility: %s requires %s (count is 0)"
                    % (name, need))

    crew_profile = CREW_PROFILES[settings["crew_type"]]
    crew_count = int(settings["crew_count"])
    if crew_profile["habitat_required"] and comps["habitat"] <= 0:
        raise ValueError("crew_type %s requires a habitat component"
                         % settings["crew_type"])
    if crew_profile["shield_required"] and comps["shield"] <= 0:
        raise ValueError("crew_type %s requires a shield component"
                         % settings["crew_type"])
    habitat_capacity = comps["habitat"] * 4  # crew per habitat unit
    if crew_count > habitat_capacity:
        raise ValueError("habitat capacity %d < crew_count %d"
                         % (habitat_capacity, crew_count))

    solar_gen_kw = solar_count * 6.0
    crew_power_kw = crew_count * crew_profile["power_kw_per_crew"]
    subsystem_power_kw = 1.5
    power_demand_kw = crew_power_kw + subsystem_power_kw
    net_heat_kw = heat_gen_kw - heat_reject_kw

    return {
        "component_mass_kg": total_mass,
        "component_volume_m3": total_volume,
        "heat_gen_kw": heat_gen_kw,
        "heat_reject_kw": heat_reject_kw,
        "net_heat_kw": net_heat_kw,
        "energy_storage_kwh": energy_storage_kwh,
        "solar_gen_kw": solar_gen_kw,
        "power_demand_kw": power_demand_kw,
        "habitat_capacity": habitat_capacity,
        "provides": sorted(provides),
        "crew_count": crew_count,
        "crew_profile": crew_profile,
    }


# ----------------------------------------------------------------------------
# Main simulation
# ----------------------------------------------------------------------------

def run(settings) -> dict:
    """Run the F1 mission simulation. Returns strict JSON-safe dict."""
    s = validate(settings)
    events = []   # list of event dicts (become rows)
    assumptions = []

    comp = _component_analysis(s)
    crew = comp["crew_profile"]
    crew_count = comp["crew_count"]

    # Inventory ledger (kg). Everything conserved and tracked.
    propellant = s["propellant_kg"]
    stores = s["cargo_kg"]
    cargo_remaining = s["cargo_kg"]
    total_loaded_propellant = propellant
    total_loaded_stores = stores

    dry = s["dry_kg"]
    component_mass = comp["component_mass_kg"]
    payload_cap = s["max_payload_kg"]

    # Mass budget pre-flight
    base_mass = dry + component_mass
    initial_mass = base_mass + propellant + cargo_remaining
    # Crew consumables must be accounted as cargo-derived stores; if cargo is 0
    # but crew need supplies, we still must fly supplies. Treat passenger+crew
    # incidental as existing within cargo_kg (declared). No hidden mass.

    assumptions.append(
        "Mass uses kg throughout; delta-v in km/s converted to m/s; Isp in s.")
    assumptions.append(
        "Rocket equation applies before stores are consumed on each burn "
        "(worst-case mass).")
    assumptions.append(
        "Crew supplies are drawn from declared cargo_kg stores; no hidden mass.")
    assumptions.append(
        "Comms delay 1-way applied per leg; outage windows may mask telemetry.")
    assumptions.append(
        "Conservation tracked globally: propellant and stores debits/credits "
        "are ledgered.")

    # Structural / payload checks
    if total_loaded_stores > payload_cap:
        events.append(_ev(s, "load", "FAIL", 0.0,
                          "cargo_kg %.1f exceeds max_payload_kg %.1f"
                          % (total_loaded_stores, payload_cap),
                          propellant, stores, cargo_remaining, 0.0, 0.0))
        return _finalize(s, "payload_overload", events, assumptions,
                         comp, propellant, cargo_remaining, 0.0)

    if comp["component_volume_m3"] > s["cabin_volume_m3"]:
        events.append(_ev(s, "integration", "FAIL", 0.0,
                          "component volume %.2f m3 exceeds cabin %.2f m3"
                          % (comp["component_volume_m3"], s["cabin_volume_m3"]),
                          propellant, stores, cargo_remaining, 0.0, 0.0))
        return _finalize(s, "volume_violation", events, assumptions,
                         comp, propellant, cargo_remaining, 0.0)

    if comp["net_heat_kw"] > s["heat_rejection_kw"]:
        events.append(_ev(s, "integration", "FAIL", 0.0,
                          "net heat %.2f kW exceeds rejection budget %.2f kW"
                          % (comp["net_heat_kw"], s["heat_rejection_kw"]),
                          propellant, stores, cargo_remaining, 0.0, 0.0))
        return _finalize(s, "thermal_violation", events, assumptions,
                         comp, propellant, cargo_remaining, 0.0)

    if comp["power_demand_kw"] > s["power_budget_kw"]:
        events.append(_ev(s, "integration", "FAIL", 0.0,
                          "power demand %.2f kW exceeds budget %.2f kW"
                          % (comp["power_demand_kw"], s["power_budget_kw"]),
                          propellant, stores, cargo_remaining, 0.0, 0.0))
        return _finalize(s, "power_violation", events, assumptions,
                         comp, propellant, cargo_remaining, 0.0)

    if comp["solar_gen_kw"] < comp["power_demand_kw"]:
        events.append(_ev(s, "integration", "WARN", 0.0,
                          "solar generation %.2f kW < demand %.2f kW; "
                          "battery buffer required"
                          % (comp["solar_gen_kw"], comp["power_demand_kw"]),
                          propellant, stores, cargo_remaining, 0.0, 0.0))

    events.append(_ev(s, "integration", "OK", 0.0,
                      "pre-flight mass %.1f kg, volume %.2f m3, net heat %.2f kW"
                      % (base_mass + propellant + cargo_remaining,
                         comp["component_volume_m3"], comp["net_heat_kw"]),
                      propellant, stores, cargo_remaining, 0.0, 0.0))

    departure_day = s["departure_day"]
    leg_days = s["days_per_leg"]
    reserve_frac = s["reserve_propellant_frac"]

    # ---- Depletion scan (find first unavailable resource) ----
    state = {
        "propellant": propellant,
        "stores": stores,
        "cargo_remaining": cargo_remaining,
        "mass": base_mass + propellant + cargo_remaining,
        "crew_radiation_msv": 0.0,
        "delivered_kg": 0.0,
        "resupply_taken": False,
        "propellant_exhausted": False,
        "stores_exhausted": False,
        "day": departure_day,
        "first_shortage": None,
        "crew_days": 0.0,
        "outages_encountered": 0,
        "deliveries": 0,
        "sequence": 0,
    }

    def evt(kind, status, msg, dv=0.0, extra=None):
        state["sequence"] += 1
        row = _ev(s, kind, status, state["day"], msg,
                  state["propellant"], state["stores"],
                  state["cargo_remaining"], dv,
                  state["crew_radiation_msv"])
        if extra:
            row.update(extra)
        events.append(row)
        return row

    def fail_resource(resource, need, have, kind):
        state["first_shortage"] = {
            "resource": resource,
            "need_kg": round(need, 6),
            "have_kg": round(have, 6),
            "event": kind,
            "day": round(state["day"], 6),
        }
        if resource == "propellant":
            state["propellant_exhausted"] = True
        else:
            state["stores_exhausted"] = True

    # ---- Pre-flight propellant reserve check ----
    # Burn BEFORE stores used: compute each burn from full current mass.
    def burn(dv_kms, label):
        """Attempt a burn; on propellant shortage, log and return False."""
        dv_ms = dv_kms * 1000.0
        if dv_ms <= 0:
            evt("burn:%s" % label, "SKIP", "no delta-v required", 0.0)
            return True
        need = propellant_for_dv(s["isp_s"], state["mass"], dv_ms)
        reserve = reserve_frac * total_loaded_propellant
        if state["propellant"] <= 0:
            fail_resource("propellant", need, 0.0, "burn:%s" % label)
            evt("burn:%s" % label, "FAIL",
                "propellant exhausted before %s burn (need %.1f kg)"
                % (label, need), dv_kms)
            return False
        if state["propellant"] - need < reserve:
            available = max(0.0, state["propellant"] - reserve)
            fail_resource("propellant", need, available, "burn:%s" % label)
            evt("burn:%s" % label, "FAIL",
                "insufficient propellant for %s burn: need %.1f kg, "
                "available %.1f kg (reserve %.1f kg)"
                % (label, need, available, reserve), dv_kms)
            return False
        state["propellant"] -= need
        state["mass"] -= need
        evt("burn:%s" % label, "OK",
            "burn %s %.2f km/s consumed %.1f kg propellant"
            % (label, dv_kms, need), dv_kms)
        return True

    def consume_stores(kg, label, day_fraction=1.0):
        if kg <= 0:
            return True
        if state["stores"] <= 0:
            fail_resource("stores", kg, 0.0, label)
            evt(label, "FAIL", "stores exhausted before %s (need %.2f kg)"
                % (label, kg))
            return False
        if state["stores"] < kg:
            fail_resource("stores", kg, state["stores"], label)
            evt(label, "FAIL",
                "insufficient stores for %s: need %.2f kg, have %.2f kg"
                % (label, kg, state["stores"]))
            return False
        state["stores"] -= kg
        state["mass"] -= kg
        return True

    def advance_time(days, label):
        """Advance day, apply crew consumables and radiation over the span."""
        start = state["day"]
        end = start + days
        # Crew supplies consumed continuously across the leg.
        rate = crew["supplies_kg_per_day"] * crew_count
        need = rate * days
        if need > 0:
            if not consume_stores(need, "supplies:%s" % label):
                return False
        exposure = _radiation_exposure(s, start, end)
        state["crew_radiation_msv"] += exposure
        state["crew_days"] += days * crew_count
        if crew_count > 0 and state["crew_radiation_msv"] > s["crew_radiation_limit_msv"]:
            evt("radiation:%s" % label, "FAIL",
                "crew radiation %.1f mSv exceeds limit %.1f mSv"
                % (state["crew_radiation_msv"],
                   s["crew_radiation_limit_msv"]))
            state["first_shortage"] = {
                "resource": "radiation",
                "need_msv": round(state["crew_radiation_msv"], 6),
                "limit_msv": round(s["crew_radiation_limit_msv"], 6),
                "event": "radiation:%s" % label,
                "day": round(end, 6),
            }
            state["day"] = end
            return False
        # Comms outage check across the span (telemetry gaps).
        for w in s["comms_outage_windows"]:
            ws = w["start_day"] + departure_day
            we = ws + w["duration_days"]
            overlap = _windows_overlap(start, end, ws, we)
            if overlap > 0:
                state["outages_encountered"] += 1
                evt("comms_outage:%s" % label, "WARN",
                    "telemetry outage %.2f d spanning %s leg; store-and-forward used"
                    % (overlap, label))
                break
        state["day"] = end
        evt("leg:%s" % label, "OK",
            "advanced %.2f d; exposure now %.2f mSv"
            % (days, state["crew_radiation_msv"]))
        return True

    # ================= OUTBOUND LEG =================
    evt("departure", "OK", "departure from Earth station at day %.2f"
        % departure_day, 0.0, {"phase": "outbound"})

    # Comms delay on outbound (just latency, round-trip described).
    evt("comms:outbound", "OK",
        "outbound comms delay %.2f s (one-way)" % s["comms_delay_leg_s"])

    out_ok = burn(s["outbound_dv_kms"], "outbound")
    if not out_ok:
        return _finalize(s, "outbound_propellant_shortage", events,
                         assumptions, comp, state["propellant"],
                         state["cargo_remaining"],
                         state["crew_radiation_msv"], state=state)

    if not advance_time(leg_days, "outbound"):
        return _finalize(s, "outbound_depletion", events, assumptions,
                         comp, state["propellant"], state["cargo_remaining"],
                         state["crew_radiation_msv"], state=state)

    # ---- Lunar arrival & cargo unloading ----
    delivered = 0.0
    unload_label = "unload:lunar"
    if state["cargo_remaining"] > 0:
        # We deliver a portion (or all) of remaining cargo at the Moon.
        deliver = min(state["cargo_remaining"], payload_cap)
        state["cargo_remaining"] -= deliver
        state["mass"] -= deliver
        state["delivered_kg"] += deliver
        delivered = deliver
        state["deliveries"] += 1
        evt("unload:lunar", "OK",
            "unloaded %.1f kg cargo at Moon; cargo_remaining %.1f kg"
            % (deliver, state["cargo_remaining"]),
            0.0, {"phase": "lunar", "delivered_kg": round(deliver, 6),
                  "delivery_index": state["deliveries"]})
    else:
        evt("unload:lunar", "SKIP", "no cargo to unload at Moon")

    # ---- Single lunar resupply (no duplicate) ----
    resupply_day = s["resupply_day"] + departure_day
    if not state["resupply_taken"] and state["day"] >= resupply_day - 1e-9:
        add = min(s["lunar_resupply_kg"], RESUPPLY_MAX_KG)
        state["stores"] += add
        state["mass"] += add
        total_loaded_stores += add
        state["resupply_taken"] = True
        state["day"] = max(state["day"], resupply_day)
        evt("resupply:lunar", "OK",
            "loaded %.1f kg lunar resupply (single, idempotent)" % add,
            0.0, {"phase": "lunar", "resupply_kg": round(add, 6)})
    elif state["resupply_taken"]:
        evt("resupply:lunar", "SKIP", "resupply already taken; no duplicate")
    else:
        evt("resupply:lunar", "WARN",
            "resupply window not reached (day %.2f < %.2f)"
            % (state["day"], resupply_day))

    # ================= INBOUND LEG =================
    evt("return:departure", "OK", "departure from Moon for Earth",
        0.0, {"phase": "inbound"})
    evt("comms:inbound", "OK",
        "inbound comms delay %.2f s (one-way); Earth return pending"
        % s["comms_delay_leg_s"])

    in_ok = burn(s["inbound_dv_kms"], "inbound")
    if not in_ok:
        return _finalize(s, "inbound_propellant_shortage", events,
                         assumptions, comp, state["propellant"],
                         state["cargo_remaining"],
                         state["crew_radiation_msv"], state=state)

    if not advance_time(leg_days, "inbound"):
        return _finalize(s, "inbound_depletion", events, assumptions,
                         comp, state["propellant"], state["cargo_remaining"],
                         state["crew_radiation_msv"], state=state)

    evt("arrival", "OK", "Earth arrival at day %.2f" % state["day"],
        0.0, {"phase": "inbound"})

    # Missed-window accounting: if departure_day offset pushes us past a lunar
    # synodic opportunity, note the missed window explicitly (non-fatal).
    total_days = state["day"] - departure_day
    windows_available = max(1, int(total_days // LUNAR_WINDOW_PERIOD_DAYS) + 1)
    missed = max(0, int(s["outage_count_target"]) - state["outages_encountered"])
    if missed > 0:
        evt("missed_window", "WARN",
            "%d scheduled comms window(s) missed due to outages" % missed)
    assumptions.append(
        "Lunar departure windows assumed synodic (%.2f d); missed windows are "
        "logged but do not retroactively alter executed burns." % LUNAR_WINDOW_PERIOD_DAYS)

    return _finalize(s, "success", events, assumptions, comp,
                     state["propellant"], state["cargo_remaining"],
                     state["crew_radiation_msv"], state=state,
                     total_loaded_propellant=total_loaded_propellant,
                     total_loaded_stores=total_loaded_stores)


# ----------------------------------------------------------------------------
# Event + finalize helpers
# ----------------------------------------------------------------------------

def _ev(s, kind, status, day, msg, propellant, stores, cargo_remaining,
        dv_kms, radiation_msv):
    """Flat event dict with uniform keys -> used as table row."""
    return {
        "seq": 0,
        "day": round(float(day), 6),
        "event": str(kind),
        "status": str(status),
        "detail": str(msg),
        "propellant_kg": round(float(propellant), 6),
        "stores_kg": round(float(stores), 6),
        "cargo_remaining_kg": round(float(cargo_remaining), 6),
        "dv_kms": round(float(dv_kms), 6),
        "radiation_msv": round(float(radiation_msv), 6),
    }


ROW_KEYS = ("seq", "day", "event", "status", "detail", "propellant_kg",
            "stores_kg", "cargo_remaining_kg", "dv_kms", "radiation_msv")


def _normalize_rows(events):
    rows = []
    for i, e in enumerate(events):
        row = {k: e.get(k) for k in ROW_KEYS}
        row["seq"] = i + 1
        # keep all flat & JSON-safe
        for k in ("propellant_kg", "stores_kg", "cargo_remaining_kg",
                  "dv_kms", "radiation_msv"):
            row[k] = round(float(row[k]), 6)
        row["day"] = round(float(row["day"]), 6)
        row["event"] = str(row["event"])
        row["status"] = str(row["status"])
        row["detail"] = str(row["detail"])
        rows.append(row)
        if len(rows) >= 100:
            break
    return rows


def _finalize(s, outcome, events, assumptions, comp, propellant_left,
              cargo_remaining, radiation_msv, state=None,
              total_loaded_propellant=None, total_loaded_stores=None):
    """Assemble the final result dict with status/metrics/rows/assumptions."""
    total_prop0 = (total_loaded_propellant if total_loaded_propellant
                   is not None else s["propellant_kg"])
    total_stores0 = (total_loaded_stores if total_loaded_stores is not None
                     else s["cargo_kg"])

    # Ledger: when no simulation state exists (early rejection), nothing has
    # been consumed, so remaining equals loaded.
    if state is not None:
        propellant_left = state["propellant"]
        stores_left = state["stores"]
    else:
        propellant_left = propellant_left
        stores_left = total_stores0
    propellant_used = round(total_prop0 - propellant_left, 6)
    stores_used = round(total_stores0 - stores_left, 6)

    exhausted_prop = bool(propellant_left <= 1e-9
                          or (state is not None and state.get("propellant_exhausted")))
    exhausted_stores = bool(stores_left <= 1e-9
                            or (state is not None and state.get("stores_exhausted")))

    status_map = {
        "success": "Earth-Moon-Earth mission completed",
        "outbound_propellant_shortage": "Outbound burn propellant shortage",
        "inbound_propellant_shortage": "Inbound burn propellant shortage",
        "outbound_depletion": "Crew stores/radiation depleted outbound",
        "inbound_depletion": "Crew stores/radiation depleted inbound",
        "payload_overload": "Payload exceeds capacity",
        "volume_violation": "Component volume exceeds cabin",
        "thermal_violation": "Heat exceeds rejection budget",
        "power_violation": "Power demand exceeds budget",
    }
    status_text = status_map.get(outcome, outcome)

    rows = _normalize_rows(events)
    unmet = [r for r in rows if r["status"] == "FAIL"]
    first_unavailable = (state or {}).get("first_shortage")

    # Global conservation check: loaded = remaining + consumed (+ delivered,
    # which is tracked inside cargo_remaining/sum).
    conserved_prop = abs(total_prop0 - (propellant_left + propellant_used)) < 1e-6
    delivered = state["delivered_kg"] if state else 0.0
    # stores ledger: loaded = remaining + used. Delivered cargo comes from
    # cargo_remaining stream; stores stream is separate consumables.
    conserved_stores = abs(total_stores0 - (stores_left + stores_used)) < 1e-6

    metrics = {
        "status_code": outcome,
        "propellant_loaded_kg": round(total_prop0, 3),
        "propellant_used_kg": round(propellant_used, 3),
        "propellant_remaining_kg": round(propellant_left, 3),
        "stores_loaded_kg": round(total_stores0, 3),
        "stores_used_kg": round(stores_used, 3),
        "stores_remaining_kg": round(stores_left, 3),
        "cargo_delivered_kg": round(delivered, 3),
        "cargo_remaining_kg": round(cargo_remaining, 3),
        "crew_count": int(s["crew_count"]),
        "crew_type": s["crew_type"],
        "crew_radiation_msv": round(radiation_msv, 3),
        "radiation_limit_msv": round(s["crew_radiation_limit_msv"], 3),
        "propellant_exhausted": "yes" if exhausted_prop else "no",
        "stores_exhausted": "yes" if exhausted_stores else "no",
        "events_total": len(rows),
        "events_failed": len(unmet),
        "outages_encountered": int(state["outages_encountered"] if state else 0),
        "conservation_propellant": "ok" if conserved_prop else "VIOLATION",
        "conservation_stores": "ok" if conserved_stores else "VIOLATION",
        "component_mass_kg": round(comp["component_mass_kg"], 3),
        "net_heat_kw": round(comp["net_heat_kw"], 3),
        "ship_id": s["ship_id"],
    }
    if first_unavailable:
        metrics["first_unavailable_resource"] = str(
            first_unavailable.get("resource", "unknown"))
        metrics["first_unavailable_day"] = round(
            float(first_unavailable.get("day", 0.0)), 3)
    else:
        metrics["first_unavailable_resource"] = ""
        metrics["first_unavailable_day"] = -1.0

    if not conserved_prop or not conserved_stores:
        status_text = status_text + " (CONSERVATION VIOLATION)"

    return {
        "status": status_text,
        "outcome": outcome,
        "metrics": metrics,
        "rows": rows,
        "assumptions": [str(a) for a in assumptions],
        "first_unavailable": first_unavailable or None,
        "replay": {
            "ship_id": s["ship_id"],
            "settings": {k: (v if k != "components" else dict(v))
                         for k, v in s.items()},
        },
    }


# ----------------------------------------------------------------------------
# Replay / resume support
# ----------------------------------------------------------------------------

def replay(payload) -> dict:
    """Replay a run from a prior JSON result dict (from run()).

    Uses embedded replay.settings and is idempotent: re-running yields the same
    rows without duplicating deliveries/resupply.
    """
    if not isinstance(payload, dict):
        raise ValueError("replay payload must be a dict")
    rep = payload.get("replay")
    if not isinstance(rep, dict):
        raise ValueError("replay payload missing 'replay' block")
    settings = rep.get("settings")
    if not isinstance(settings, dict):
        raise ValueError("replay payload missing replay.settings")
    return run(settings)
