"""Illustrative lunar industry ledger. All flows and stocks are kilograms."""
from math import isfinite


def example():
    return dict(years=200, outage_month=61, outage_months=18, imports_kg_year=120,
                power_kw=100, robots=10, spare_stock_kg=90, repair_kg_year=120,
                build_kg_year=480, food_kg_year=240, farm_kg_year=240,
                recycling_fraction=0.5)


def validate(settings, defaults, integers):
    if not isinstance(settings, dict) or settings.keys() != defaults.keys():
        raise ValueError("Expected the example settings fields")
    for key, value in settings.items():
        if (type(value) not in (int, float) or not 0 <= value <= 1e15 or
                not isfinite(value) or (key in integers and type(value) != int)):
            raise ValueError("Invalid " + key)


def _simulate(s, months, stride):
    stock = s["spare_stock_kg"]
    built = mined = imported = slag = discarded = recycled = downtime = 0
    first = None
    rows = []
    for start in range(0, months, stride):
        end = min(start + stride, months)
        dt = (end - start) / 12
        outage = s["outage_month"] - 1
        lost = max(0, min(end, outage + s["outage_months"]) - max(start, outage))
        shipment = s["imports_kg_year"] * (end - start - lost) / 12
        imported += shipment
        stock += shipment
        # Repairs draw on opening inventory. Recovered scrap enters next cycle.
        due = s["repair_kg_year"] * dt
        repaired = min(stock, due)
        uptime = repaired / due if due else 1
        downtime += (1 - uptime) * dt
        stock -= repaired
        scrap = repaired * s["recycling_fraction"]
        discarded += repaired - scrap
        recycled += scrap
        capacity = min(s["robots"] / 10, s["power_kw"] / 100, 1) * uptime
        ore = 1000 * capacity * dt
        metal = ore * 0.8
        parts = metal * 0.8
        mined += ore
        slag += ore - parts
        stock += parts
        demand = s["build_kg_year"] * dt
        construction = min(stock, demand, 600 * capacity * dt)
        built += construction
        stock += scrap - construction
        food_gap = max(0, s["food_kg_year"] - s["farm_kg_year"] * capacity) * dt
        for name, missing in (("repair spares", due - repaired), ("food", food_gap),
                              ("construction", demand - construction)):
            if first is None and missing > 1e-8:
                first = dict(month=end, dependency=name, shortfall_kg=missing)
        if end % 12 == 0:
            rows.append(dict(year=end // 12, mined_kg=mined, built_kg=built,
                             spare_stock_kg=stock, downtime_years=downtime))
    residual = s["spare_stock_kg"] + mined + imported - (built + stock + slag + discarded)
    return dict(rows=rows, first_shortfall=first, built_kg=built, spare_stock_kg=stock,
                imported_kg=imported, recycled_kg=recycled, mass_residual_kg=residual)


def run(settings, checkpoint=None, steps=None):
    validate(settings, example(), {"years", "robots", "outage_month", "outage_months"})
    if not 1 <= settings["years"] <= 200 or settings["outage_month"] < 1 or settings["recycling_fraction"] > 1:
        raise ValueError("Invalid horizon, interruption or recovery")
    start = 0
    if checkpoint is not None:
        if not isinstance(checkpoint, dict) or type(checkpoint.get("year")) != int:
            raise ValueError("Invalid settlement checkpoint")
        start = checkpoint["year"]
        if not 1 <= start <= settings["years"] or checkpoint != _checkpoint(settings, start):
            raise ValueError("Inconsistent settlement checkpoint")
    if steps is not None and (type(steps) != int or steps < 1):
        raise ValueError("Expected positive years")
    year = min(settings["years"], start + (steps or settings["years"]))
    coarse = _simulate(settings, year * 12, 12)
    fine = _simulate(settings, year * 12, 1)
    done = year == settings["years"]
    return dict(status="partial" if not done else "shortfall" if fine["first_shortfall"] else "ok",
                done=done, checkpoint=_checkpoint(settings, year), rows=coarse.pop("rows"),
                metrics=dict(built_kg=coarse["built_kg"], mass_residual_kg=coarse["mass_residual_kg"],
                             annual_minus_monthly_kg=coarse["built_kg"] - fine["built_kg"]),
                first_shortfall=fine["first_shortfall"], annual=coarse,
                assumptions=["Illustrative lunar factory. Annual totals compared with monthly replay.",
                             "10 robots and 100 kW mine 1000 kg/year. Refining and fabrication each yield 80%.",
                             "Imports are spares. Repairs precede mining. Construction capped at 600 kg/year.",
                             "Food is a separate capacity check outside the industrial mass balance."])


def _checkpoint(settings, year):
    # A deterministic replay cursor, not a mutable inventory supplied by the client.
    from .workflow import _digest
    return dict(year=year, fingerprint=_digest(["lunar-v1", settings, year]))
