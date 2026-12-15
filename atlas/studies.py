"""Synthetic orbital recovery and an illustrative Mars logistics trade study."""
import math
from itertools import product

from .settlement import validate


def example():
    return dict(study="orbit", mu_m3_s2=3.986004418e14, holdout_scale=1.0)


def mars_example():
    return dict(study="mars", start_year=2030, annual_launch_kg=4000000,
                cost_per_kg=1500, budget=250000000000, independent_years=5,
                food_kg_person_year=250, spares_kg_person_year=50)


def run(settings):
    if not isinstance(settings, dict) or settings.get("study") not in ("orbit", "mars"):
        raise ValueError("Expected orbit or mars")
    s = settings.copy()
    study = s.pop("study")
    defaults = example() if study == "orbit" else mars_example()
    defaults.pop("study")
    if study == "mars":
        validate(s, defaults, {"start_year", "independent_years"})
        if not 1 <= s["independent_years"] <= 50 or not 2000 <= s["start_year"] < 2080:
            raise ValueError("Invalid Mars horizon")
        return _mars(s)
    mu, scale = s["mu_m3_s2"], s["holdout_scale"]
    if type(mu) not in (int, float) or not 1 <= mu <= 1e30 or type(scale) not in (int, float) or not 0 < scale <= 100:
        raise ValueError("Invalid synthetic data parameters")
    # Fit log(T) = intercept + p log(a) using training observations only.
    def period(a):
        return 2 * math.pi * math.sqrt(a**3 / mu)
    train = [(math.log(a), math.log(period(a))) for a in (7e6, 1e7, 2e7, 4e7)]
    x, y = (sum(column) / len(train) for column in zip(*train))
    p = sum((u-x)*(v-y) for u, v in train) / sum((u-x)**2 for u, v in train)
    coefficient = math.exp(y - p*x)
    rows = []
    for a in (8e6, 1.5e7, 5e7):
        observed = period(a) * scale
        prediction = coefficient * a**p
        rows.append(dict(axis_m=a, observed_s=observed, predicted_s=prediction,
                         relative_error=abs(prediction / observed - 1)))
    failures = [r for r in rows if r["relative_error"] > 1e-9]
    # a^p mu^-1/2 carries L^(p-3/2) T.
    dimensions = abs(p - 1.5) < 1e-9
    return dict(status="ok" if dimensions and not failures else "counterexample",
                metrics=dict(exponent=p, coefficient=coefficient, dimensions_pass=dimensions,
                             max_relative_error=max(r["relative_error"] for r in rows)),
                rows=rows, counterexamples=failures,
                assumptions=["Synthetic two-body periods in seconds. Training axes 7, 10, 20 and 40 Mm.",
                             "Assumed inverse square-root dependence on mu. Fitted axis exponent must cancel length.",
                             "Holdout scale perturbs only test observations. No observational validation."])


def _mars(s):
    rows = []
    years = 2080 - s["start_year"]
    for factor, automated, cost_factor in product((2, 4), (False, True), (0.5, 1, 2)):
        # kg per resident per year. Pre-position enough stock for net deficits.
        food, spares = (240, 45) if automated else (180, 20)
        deficit = max(0, s["food_kg_person_year"] - food) + max(0, s["spares_kg_person_year"] - spares)
        reserve = deficit * s["independent_years"] * 10000
        launched = (10000 * (4500 if automated else 4100) + reserve) * factor
        cost = launched * s["cost_per_kg"] * cost_factor
        violations = []
        if launched > years * s["annual_launch_kg"]:
            violations.append("launch capacity by 2080")
        if cost > s["budget"]:
            violations.append("budget")
        rows.append(dict(launch_to_surface_ratio=factor, automated=automated, price_factor=cost_factor,
                         reserve_kg=reserve, earth_launch_kg=launched, cost_usd=cost, violations=violations))
    feasible = [r for r in rows if r["price_factor"] == 1 and not r["violations"]]
    best = min(feasible, key=lambda r: r["earth_launch_kg"], default=None)
    return dict(status="ok" if best else "infeasible", rows=rows, best=best,
                metrics=dict(residents=10000, target_year=2080, independent_years=s["independent_years"],
                             minimum_launch_kg=best["earth_launch_kg"] if best else None),
                assumptions=["Illustrative grid only. Base price determines feasibility. Propulsion represented by launch mass ratios 2 and 4.",
                             "Delivered habitat and transport allocation 4100 kg/person or 4500 with automation.",
                             "Annual local food/spares kg per resident 180/20 or 240/45 automated.",
                             "No food or spare imports after 2080 for the selected interval, including pre-positioned reserves.",
                             "Assumes steady production, closed water and air, sufficient power and no losses. Excludes build-up operations."])
