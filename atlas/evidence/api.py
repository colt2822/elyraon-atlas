"""One call for ATLAS: assess a candidate without changing anything in ATLAS."""
from . import adversarial as adv
from . import verdict as vd
from .kernel import Law, Params
from .report import input_hash


def assess(atlas_params):
    """Three axis verdicts, a claim verdict and the findings behind them, for an ATLAS parameter dict (about 10 s)."""
    p = Params.from_atlas(atlas_params)
    art = adv.numerical_artifacts(p)
    variants = adv.model_variants(p)
    violations = adv.physical_violations(p)
    material = adv.material_check(p)
    base = variants["baseline"]["status"]
    flips = sorted(n for n, o in variants.items() if o["status"] != base)
    captured = base == "bound"
    measured = [variants[f"star:{s}"]["status"] for s in ("kervella2017", "akeson2021")]
    return dict(
        input_sha256=input_hash(atlas_params), status=base, assumptions_that_flip_it=flips,
        violations=violations, material=material, extrapolations=adv.extrapolations(p),
        verdicts=dict(
            numerical=vd.numerical(ran=True, converged=art["converged"], outcome_flips=art["outcome_flips"]).value,
            model_validity=vd.model_validity(
                tested=True, violations=violations,
                flips_within_uncertainty=any(f"light force {x}" in flips for x in ("-1.0%", "+1.0%"))).value,
            claim=vd.claim(tested=True,
                           fails_at_measured_inputs=captured and all(s != "bound" for s in measured)).value,
            engineering=vd.engineering(tested=True, contradicts_measured_material=material["contradicts"]).value),
    )
