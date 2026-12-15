"""Build the evidence reports.  Run from the repository root, one thread, low priority:

    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 nice -n 19 .venv/bin/python -m atlas.evidence [section ...]

Sections: audit sealed reproduce claims boundaries guidance montecarlo external budget  (default: all)
"""
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from . import adversarial as adv
from . import constants as k
from . import uncertainty as unc
from . import verdict as vd
from .kernel import C, Law, Params, light
from .legacy import mission13_two_ways
from .report import HERE, record, sha256, write
from .trajectory import Stow, encounter, residual_unbinding_fraction, reverse_shoot, to_turn, years_to_arrive
from .units import audit_equations

OUT = HERE / "reports"
REPLAY = "OMP_NUM_THREADS=1 nice -n 19 .venv/bin/python -m atlas.evidence "
DATA = HERE / "data"


def reports():
    return json.loads((DATA / "atlas_reports.json").read_text())


def candidates():
    r = reports()
    return {
        "mission13": Params.from_atlas(r["1"]["report"]["original"]["params"]),
        "A_5.01": Params.from_atlas(r["1"]["report"]["tuned"]["params"]),
        "B_5.20": Params.from_atlas(r["2"]["report"]["tuned"]["params"]),
    }


def sealed():
    """The pre-registered predictions against ATLAS: the only INDEPENDENTLY_REPRODUCED claim.

    Verifies the sealed files against PREREG.txt, then compares the sealed numbers (not a re-run of
    later code) with the reports. Timestamps come from data/seal.json and are self-attested.
    """
    seal = json.loads((DATA / "seal.json").read_text())
    stored = {"model.py": "prereg_model.py.txt", "checks.py": "prereg_checks.py.txt",
              "predict.py": "prereg_predict.py.txt", "predictions.json": "prereg_predictions.json"}
    listed = dict(line.split()[::-1] for line in (DATA / "PREREG.txt").read_text().splitlines()
                  if len(line.split()) == 2)
    intact = {n: sha256((DATA / f).read_bytes()) == listed[n] for n, f in stored.items()}
    pred = json.loads((DATA / "prereg_predictions.json").read_text())["predictions"]
    data = reports()
    worst, mismatches, compared = {}, [], 0

    def cmp(field, theirs, mine):
        nonlocal compared
        compared += 1
        worst[field] = max(worst.get(field, 0), abs(mine / theirs - 1))

    for key, i, row in (("M13@5.01", "1", "original"), ("A@5.01", "1", "tuned"), ("B@5.01", "2", "tuned")):
        r, o = data[i]["report"][row], pred[key]["0"]
        cmp("stow_R", r["stow"], o["r_stow_R"])
        cmp("energy", r["energy"], o["eps_J_per_kg"])
        cmp("peak_T_K", r["peak"], o["peak_T_K"])
        cmp("closest_R", r["closest"], o["min_future_r_R"])
        if r["exit"] is not None:
            cmp("v_inf", r["exit"], o["v_inf_kms"])
        if r["periodDays"] is not None:
            cmp("period", r["periodDays"], o["period_yr"] * 365.25)
    for key, i in (("A@5.01", "1"), ("B@5.01", "2")):
        for q in data[i]["report"]["delays"]:
            if str(int(q["seconds"])) in pred[key] and q["seconds"] == int(q["seconds"]):
                o = pred[key][str(int(q["seconds"]))]
                cmp("delay_energy", q["energy"], o["eps_J_per_kg"])
                cmp("delay_closest_R", q["closest"], o["min_future_r_R"])
    match = all(intact.values()) and max(v for f, v in worst.items() if f != "peak_T_K") < 1e-7
    conv = json.loads((DATA / "prereg_predictions.json").read_text())["convergence_max_abs_change"]
    converged = max(c["r_stow_R"] for c in conv.values()) < 1e-8
    rec = record(
        "Sealed predictions match ATLAS v5 (three cases and their 1 s and 2 s delays)",
        dict(seal=seal), dict(sealed_files_intact=intact, values_compared=compared, worst_relative=worst,
                              convergence=conv),
        dict(numerical=vd.numerical(ran=True, converged=converged, independent_match=match,
                                    preregistered_at=seal["sealed"], compared_at=seal["first_fetch"]),
             model_validity=vd.model_validity(), engineering=vd.engineering()),
        replay=REPLAY + "sealed")
    write(OUT / "preregistration.json", rec)
    print("sealed", rec["verdicts"]["numerical"], compared, worst)


def reproduce():
    """Every ATLAS report row against the evidence kernel (written after the comparison)."""
    worst, mismatches, rows = {}, [], 0
    data = reports()

    def cmp(field, theirs, mine):
        worst[field] = max(worst.get(field, 0), abs(mine / theirs - 1) if theirs else abs(mine))

    for i in ("1", "2"):
        d = data[i]["report"]
        for row in [d["original"], d["tuned"]] + d["sweep"] + d["materials"] + d["grid"]:
            o = encounter(Params.from_atlas(row["params"]))
            rows += 1
            cmp("stow_R", row["stow"], o["turn_R"])
            cmp("closest_R", row["closest"], min(o["sail_min_R"], o["future_min_R"]))
            cmp("peak_T_K", row["peak"], o["peak_T_K"])
            if "energy" in row:
                cmp("energy", row["energy"], o["energy_J_kg"])
            if o["status"] != row["status"]:
                mismatches.append([row["params"], row["status"], o["status"]])
        p = Params.from_atlas(d["tuned"]["params"])
        turn = to_turn(p, Law())
        for q in d["delays"]:
            o = encounter(p, stow=Stow(delay_s=q["seconds"]), turn=turn)
            rows += 1
            cmp("delay_closest_R", q["closest"], min(o["sail_min_R"], o["future_min_R"]))
            cmp("delay_energy", q["energy"], o["energy_J_kg"])
            if o["status"] != q["status"]:
                mismatches.append([q["seconds"], q["status"], o["status"]])
    ok = not mismatches and max(worst[x] for x in worst if x != "peak_T_K") < 1e-7
    rec = record(
        "Evidence kernel reproduces every ATLAS v5 report row", dict(report_sha256={
            i: data[i]["sha256"] for i in ("1", "2")}),
        dict(rows=rows, worst_relative=worst, status_mismatches=mismatches,
             note="peak_T differs because ATLAS takes the maximum of 301 samples. This kernel was written "
                  "after ATLAS source was read, so it does not count as blind reproduction; see preregistration.json",
             not_covered="3x3x3 combined screen (189 cases), checked in the external pre-registration bundle only"),
        dict(numerical=vd.numerical(ran=True, converged=ok), model_validity=vd.model_validity(),
             engineering=vd.engineering()),
        replay=REPLAY + "reproduce", tolerances=dict(rtol=1e-12))
    write(OUT / "reproduction.json", rec)
    print("reproduce", rec["verdicts"]["numerical"], rows, worst)


def claims():
    """Each headline capture, attacked."""
    for name, p in candidates().items():
        art = adv.numerical_artifacts(p)
        variants = adv.model_variants(p)
        violations = adv.physical_violations(p)
        material = adv.material_check(p)
        base = variants["baseline"]["status"]
        within = [variants[f"light force {x}"]["status"] for x in ("-1.0%", "+1.0%")]
        measured = [variants[f"star:{s}"]["status"] for s in ("kervella2017", "akeson2021")]
        captured = base == "bound"
        verdicts = dict(
            numerical=vd.numerical(ran=True, converged=art["converged"], outcome_flips=art["outcome_flips"]),
            model_validity=vd.model_validity(tested=True, violations=violations,
                                             flips_within_uncertainty=any(s != base for s in within)),
            claim=vd.claim(tested=True,
                           fails_at_measured_inputs=captured and all(s != "bound" for s in measured)),
            engineering=vd.engineering(tested=True, contradicts_measured_material=material["contradicts"]))
        rec = record(
            f"{name}: ATLAS reports '{base}'", asdict(p),
            dict(baseline=variants["baseline"], artifacts=art, variants=variants, violations=violations,
                 material=material, extrapolations=adv.extrapolations(p)),
            verdicts, replay=REPLAY + "claims",
            tolerances=dict(rtol=[1e-9, 1e-11, 1e-13], rk4_eta=[0.04, 0.02, 0.01]))
        write(OUT / f"claim_{name}.json", rec)
        print(name, rec["verdicts"])


def boundaries():
    d = reports()["1"]["report"]
    rows = []
    for row in d["sweep"]:
        p = Params.from_atlas(row["params"])
        b = unc.boundaries(p)
        t0, y0, _ = to_turn(p, Law())
        f, lightness = residual_unbinding_fraction(p, y0)
        rows.append(dict(stow_R=row["stow"], **b, residual_unbinding_fraction=f,
                         residual_unbinding_area_m2=f * p.area, lightness_number=lightness,
                         **unc.stow_limits(p)))
        print("boundary", round(row["stow"], 2), b)
    cand = candidates()
    res = dict(light_scale_windows=rows,
               sensitivity_per_percent={n: unc.sensitivity(cand[n]) for n in ("A_5.01", "B_5.20")})
    write(OUT / "boundaries.json", record(
        "Failure boundaries in light force per unit mass", {n: asdict(p) for n, p in cand.items()}, res,
        dict(numerical=vd.numerical(ran=True), model_validity=vd.model_validity(),
             engineering=vd.engineering()), replay=REPLAY + "boundaries", tolerances=dict(rtol=1e-12)))


def guidance():
    cand = candidates()
    res = {}
    for name in ("A_5.01", "B_5.20"):
        res[name] = {}
        for x in (-0.035, -0.02, -0.01, -0.001, 0.0, 0.001, 0.01, 0.02):
            g = unc.guidance_bound(replace(cand[name], light_scale=1 + x), pitches=np.arange(20, 60.01, 0.5))
            res[name][f"{x:+.3f}"] = g
            print("guidance", name, x, g)
    write(OUT / "guidance_bound.json", record(
        "Perfect-information search: constant pitch cap x stow time against a light-force error",
        {n: asdict(cand[n]) for n in res}, res,
        dict(numerical=vd.numerical(ran=True), model_validity=vd.model_validity(),
             engineering=vd.engineering()), replay=REPLAY + "guidance",
        tolerances=dict(rtol=1e-10, pitch_step_deg=0.5, stow_grid=4000)))


def montecarlo(n=600, seed=20261213):
    cand = candidates()
    # Ideal navigation and manufacture: only the measured stellar 1-sigma values.
    star = dict(light_scale=0.0100, M_sun=0.0027, R_sun=0.0045)
    res = {}
    for name in ("A_5.01", "B_5.20"):
        p = cand[name]
        configs = {
            "atlas_inputs_tiny_errors": {"light_scale": 1e-4, "density_mg_m2": 1e-4},
            "atlas_inputs_0.1pct": {"light_scale": 1e-3, "density_mg_m2": 1e-3},
            "atlas_inputs_measured_sigma": star,
        }
        for label, sig in configs.items():
            path = OUT / f"mc_{name}_{label}.jsonl"
            res[f"{name}/{label}"] = unc.monte_carlo(p, sig, n, seed, str(path))
            print("mc", name, label, res[f"{name}/{label}"]["counts"])
        # Retuned at the measured central values, then the measured uncertainty applied.
        q = reverse_shoot(p.star("akeson2021"), Law(), 5.1)
        path = OUT / f"mc_{name}_retuned_akeson_5.10R.jsonl"
        if name == "A_5.01":
            res["retuned_akeson_5.10R/measured_sigma"] = unc.monte_carlo(q, star, n, seed, str(path))
            print("mc retuned", res["retuned_akeson_5.10R/measured_sigma"]["counts"])
    write(OUT / "montecarlo.json", record(
        "Open-loop capture probability", {m: asdict(p) for m, p in cand.items()}, res,
        dict(numerical=vd.numerical(ran=True),
             model_validity=vd.model_validity(tested=True, flips_within_uncertainty=any(
                 0 < r["capture_probability"] < 1 for n, r in res.items() if n.endswith("measured_sigma"))),
             engineering=vd.engineering()), replay=REPLAY + "montecarlo",
        seeds=[seed], tolerances=dict(rtol=1e-10, interval="Wilson 95%")))


def external():
    """Measured stellar inputs, retuned design, published benchmarks, legacy model, neighbours."""
    cand = candidates()
    res = {}
    retuned = {}
    for star in ("atlas", "kervella2017", "akeson2021"):
        s = k.STARS[star]
        for target in (5.01, 5.1, 5.2):
            q = reverse_shoot(cand["A_5.01"].star(star), Law(), target)
            o = encounter(q)
            dist = s["distance_ly"].value
            retuned[f"{star}/{target}R"] = dict(
                speed_pct=q.speed_pct, offset=q.offset, status=o["status"], energy_J_kg=o["energy_J_kg"],
                years=years_to_arrive(q, o["t_turn_s"], dist), distance_ly=dist,
                under_100_years=bool(years_to_arrive(q, o["t_turn_s"], dist) < 100))
    res["retuned_by_stellar_set"] = retuned
    res["mission13_two_models"] = mission13_two_ways()
    res["heller_radial_benchmark"] = heller()
    res["neighbours"] = neighbours(cand["A_5.01"], cand["B_5.20"])
    write(OUT / "external.json", record(
        "Behaviour outside the reports' own assumptions", {m: asdict(p) for m, p in cand.items()}, res,
        dict(numerical=vd.numerical(ran=True), model_validity=vd.model_validity(),
             engineering=vd.engineering()), replay=REPLAY + "external"))
    print(json.dumps(res, indent=1, default=float))


def budget():
    """Size of each effect against what the capture can tolerate (case A, 5.01 R)."""
    p = candidates()["A_5.01"]
    base = encounter(p, thermal=False)
    s = unc.sensitivity(p)
    binding = -base["energy_J_kg"]
    tol = {name: 0.01 * binding / abs(v["energy_J_kg"]) for name, v in s.items()}   # fraction to unbind
    v0 = p.speed_pct / 100 * C
    d = k.STARS["akeson2021"]["distance_ly"].value * k.LIGHT_YEAR.value
    b = p.offset * p.R_ref_sun * k.R_SUN.value
    # Gas drag on a face-on sail: Bethe stopping in carbon (I = 81 eV assumed, bulk approximation).
    beta2 = (v0 / C) ** 2
    dedx = 0.307075 * (6 / 12.011) / beta2 * (np.log(2 * 510998.95 * beta2 / 81.0) - beta2)   # MeV cm2/g
    sail_g_cm2 = p.density_mg_m2 * 1e-7
    dE = dedx * sail_g_cm2 * 1.602176634e-13                                                   # J per proton
    drag = {f"N_H={N:.0e}/cm2": N * 1e4 * dE / v0 / (p.mass / p.area) for N in (3e17, 1e18)}  # m/s
    _, _, legs = to_turn(p, Law())
    peak = max(np.linalg.norm(light(p, Law(), y[:2], y[2:]).accel)
               for leg in legs for t in np.linspace(leg.t[0], leg.t[-1], 400) for y in [leg.sol(t)])
    force = p.mass * peak
    side = np.sqrt(p.area)
    inertia = p.area * p.density_mg_m2 * 1e-6 * side ** 2 / 12
    res = dict(
        unbinding_tolerance=dict(
            speed_m_s=tol["speed_pct"] * v0, offset_km=tol["offset"] * b / 1e3,
            pitch_deg=tol["pitch_deg"] * p.pitch_deg, areal_density_percent=tol["density_mg_m2"] * 100,
            light_scale_percent=tol["light_scale"] * 100, stellar_mass_percent=tol["M_sun"] * 100,
            aim_microarcsec=tol["offset"] * b / d * 206264.806e6),
        interstellar_gas=dict(stopping_MeV_cm2_g=dedx, delta_v_m_s_face_on=drag,
                              column_source="Hoang et al. 2017 (arXiv:1608.05284), log N_H = 17.5 to 18"),
        edge_on_stow_coupling=edge_on(p),
        structure=dict(peak_light_force_N=force, payload_tether_load_N=p.payload_g * 1e-3 * peak,
                       torque_Nm_per_mm_offset=force * 1e-3,
                       seconds_to_turn_40deg_at_1mm=float(np.sqrt(2 * np.radians(40) / (force * 1e-3 / inertia))),
                       note="rigid square plate, payload inertia ignored"),
    )
    write(OUT / "perturbation_budget.json", record(
        "Tolerances and perturbation sizes for case A", asdict(p), res,
        dict(numerical=vd.numerical(ran=True), model_validity=vd.model_validity(), engineering=vd.engineering()),
        replay=REPLAY + "budget"))
    print(json.dumps(res, indent=1, default=float))


def edge_on(p, r_R=5.01):
    """Light force on a flat sail turned near edge-on, as a fraction of the face-on force."""
    r = r_R * p.R
    full = light(replace(p, pitch_deg=0.0), Law("quad", 48, 96), [r, 0], [0, 0]).force[0]
    out = {}
    for off in (0.0, 0.5, 1.0, 2.0, 5.0):
        F = light(replace(p, pitch_deg=90.0 - off, steer_R=r_R), Law("quad", 48, 96), [r, 0], [0, 0]).force
        out[f"{off} deg from edge-on"] = dict(radial=float(F[0] / full), tangential=float(F[1] / full))
    return out


def heller():
    """Radial photon-only speed from the published integral (static disk, ideal mirror)."""
    from scipy.integrate import quad
    out = {}
    integral = quad(lambda x: 1 - (1 - 1 / x ** 2) ** 1.5, 5, np.inf, epsabs=0, epsrel=1e-12)[0]
    R = 1.224 * k.R_SUN.value
    esc = np.sqrt(2 * 1.10 * k.GM_SUN.value / (5 * R))
    for name, L, A, M, paper in (("HH2017 1g 10m2", 1.522, 10, 1e-3, 1200),
                                 ("HHK2017 Table 2", 1.56, 1e5, 0.086, 12919)):
        vp = np.sqrt(2 * L * k.L_SUN.value * A * integral / (3 * np.pi * C * R * M))
        out[name] = dict(published_km_s=paper, photon_only_km_s=vp / 1e3,
                         with_gravity_km_s=np.sqrt(vp * vp - esc * esc) / 1e3,
                         eq4_speed_difference_km_s=(vp - esc) / 1e3)
    return out


def neighbours(pa, pb):
    """Alpha Cen B held at periastron distance, four directions: its gravity and light on the sail."""
    o = k.ORBIT
    a_au = o["a_arcsec"] / o["parallax_arcsec"]
    d = a_au * (1 - o["e"]) * k.AU.value
    mu_b = k.ALPHA_CEN_B["M"].value * k.GM_SUN.value
    L_b = k.ALPHA_CEN_B["L"].value * k.L_SUN.value
    out = dict(semimajor_axis_au=a_au, periastron_au=d / k.AU.value)
    mA, mB = k.STARS["akeson2021"]["M"].value, k.ALPHA_CEN_B["M"].value
    out["A_reflex_speed_km_s_mean"] = 2 * np.pi * a_au * mB / (mA + mB) * k.AU.value / (
        o["period_yr"] * k.JULIAN_YEAR.value) / 1e3
    out["pm_error_position_at_arrival_km"] = (o["pm_sigma_masyr"] * 97 / 1000 / o["parallax_arcsec"]
                                             * k.AU.value / 1e3)
    for name, p in (("A_5.01", pa), ("B_5.20", pb)):
        base = encounter(p, rtol=1e-11, thermal=False)
        worst = dict(turn_R=0.0, energy_J_kg=0.0, energy_gravity_only_J_kg=0.0, energy_light_only_J_kg=0.0)
        for ang, part in [(a, b) for a in (0, 90, 180, 270) for b in ("both", "gravity", "light")]:
            u = np.array([np.cos(np.radians(ang)), np.sin(np.radians(ang))])

            def extra(t, s, u=u, p=p, part=part):
                rel = d * u - s[:2]
                r = np.linalg.norm(rel)
                n = rel / r
                tidal = mu_b * (rel / r ** 3 - u / d ** 2)          # relative to star A
                x, y = s[0], s[1]
                from .kernel import normal
                N = normal(p, x, y)[2][:2]
                c = -n @ N                                          # photons travel along -n
                P = L_b / (4 * np.pi * r * r * C)
                push = P * p.area * abs(c) * (p.absorption * -n + 2 * (1 - p.absorption) * c * N) / p.mass
                return {"both": tidal + push, "gravity": tidal, "light": push}[part]

            q = encounter(p, rtol=1e-11, thermal=False, extra=extra)
            if part != "both":
                key = f"energy_{part}_only_J_kg"
                worst[key] = max(worst[key], abs(q["energy_J_kg"] - base["energy_J_kg"]))
                continue
            worst["turn_R"] = max(worst["turn_R"], abs(q["turn_R"] - base["turn_R"]))
            worst["energy_J_kg"] = max(worst["energy_J_kg"], abs(q["energy_J_kg"] - base["energy_J_kg"]))
            worst["status_" + str(ang)] = q["status"]
        out[name] = worst
    return out


SECTIONS = dict(sealed=sealed, reproduce=reproduce, claims=claims, boundaries=boundaries, guidance=guidance,
                montecarlo=montecarlo, external=external, budget=budget)


def main(argv):
    names = argv or ["audit", *SECTIONS]
    OUT.mkdir(exist_ok=True)
    for name in names:
        if name == "audit":
            res = dict(dimensions=audit_equations(), force_paths=adv.force_path_agreement())
            write(OUT / "dimensions.json", record(
                "Main equations are dimensionally consistent; force formulations agree", {}, res,
                dict(numerical=vd.numerical(ran=True, converged=True), model_validity=vd.model_validity(),
                     engineering=vd.engineering()), replay=REPLAY + "audit"))
            print("audit ok", res["force_paths"])
        else:
            SECTIONS[name]()


if __name__ == "__main__":
    main(sys.argv[1:])
