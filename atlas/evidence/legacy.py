"""The only module that runs ATLAS physics, so that it can be compared with ours."""
from .trajectory import encounter
from .kernel import Law, Params

MISSION13 = dict(speed=4.365173083222335, offset=1.0129121632256204, pitch=40, exponent=10)


def mission13_two_ways():
    from atlas.interstellar import mission

    old = mission(dict(MISSION13, star="A", drive="sail", payload=1, area=100000, density=0.85,
                       absorption=100, emissivity=0.8, limit=450))["encounter"]
    new = encounter(Params(speed_pct=MISSION13["speed"], offset=MISSION13["offset"]), Law(), thermal=False)
    keep = ("status", "stow", "closest", "exit", "periodDays", "temperature")
    return {"atlas.interstellar (served by /interstellar)": {x: old[x] for x in keep},
            "evidence kernel": {x: new[x] for x in ("status", "turn_R", "v_inf_kms")}}
