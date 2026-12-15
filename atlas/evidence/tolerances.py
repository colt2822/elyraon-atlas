"""Two-sided, root-found tolerances of case A, one quantity at a time.

    nice -n 19 .venv/bin/python -m atlas.evidence.tolerances
"""
from dataclasses import asdict, replace

from scipy.optimize import brentq

from . import verdict as vd
from .__main__ import OUT, candidates
from .report import record, write
from .uncertainty import outcome
from .kernel import Law


def two_sided(p, name, first_step):
    """Largest negative and positive change of one field that keeps a bound orbit clear of 5 R."""
    x0 = getattr(p, name)

    def margin(d):
        o = outcome(replace(p, **{name: x0 + d}), Law(), 1e-12)
        return min(min(o["sail_min_R"], o["future_min_R"]) - 5 + 1e-7, -o["energy_J_kg"] / 1e9)

    edges = []
    for sign in (-1, 1):
        inside, d = 0.0, sign * first_step
        while margin(d) > 0:
            inside, d = d, d + sign * first_step
        edges.append(float(brentq(margin, min(inside, d), max(inside, d), xtol=first_step * 1e-6)))
    return edges


def main():
    p = candidates()["A_5.01"]
    steps = dict(light_scale=2.5e-4, density_mg_m2=2e-4, speed_pct=5e-4, offset=1e-3, pitch_deg=0.05)
    res = {name: dict(zip(("minus", "plus"), two_sided(p, name, s))) for name, s in steps.items()}
    res["units"] = dict(light_scale="fraction", density_mg_m2="mg/m2 (absolute)", speed_pct="percentage points of c",
                        offset="R_ref", pitch_deg="degrees", speed_m_s="m/s", offset_km="km")
    res["density_percent"] = {side: v / p.density_mg_m2 * 100 for side, v in res["density_mg_m2"].items()}
    res["speed_m_s"] = {side: v / 100 * 299792458.0 for side, v in res["speed_pct"].items()}
    res["offset_km"] = {side: v * p.R_ref_sun * 6.957e8 / 1e3 for side, v in res["offset"].items()}
    write(OUT / "two_sided_tolerances.json", record(
        "How far each input of case A may move before capture is lost", asdict(p), res,
        dict(numerical=vd.numerical(ran=True), model_validity=vd.model_validity(), engineering=vd.engineering()),
        replay="OMP_NUM_THREADS=1 nice -n 19 .venv/bin/python -m atlas.evidence.tolerances",
        tolerances=dict(rtol=1e-12)))
    for name in ("density_percent", "speed_m_s", "offset_km"):
        print(name, res[name])


if __name__ == "__main__":
    main()
