import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

import atlas.evidence
from atlas.evidence import uncertainty as unc
from atlas.evidence import verdict as vd
from atlas.evidence.kernel import Law, Params
from atlas.evidence.trajectory import Stow, encounter, rk4_turn, to_turn

DATA = Path(atlas.evidence.__file__).parent / "data"
SLOW = unittest.skipUnless(os.environ.get("ATLAS_EVIDENCE_SLOW") == "1", "set ATLAS_EVIDENCE_SLOW=1")
CASES = {"M13": (4.365173083222335, 1.0129121632256204), "A": (4.493810435422738, 0.994629022507108),
         "B": (4.406149543804927, 0.7613581886464827)}


def case(name):
    speed, offset = CASES[name]
    return Params(speed_pct=speed, offset=offset)


class Preregistered(unittest.TestCase):
    """Predictions sealed before ATLAS results were read."""

    def test_no_delay_predictions(self):
        pred = json.loads((DATA / "prereg_predictions.json").read_text())["predictions"]
        for name in CASES:
            want = pred[f"{name}@5.01"]["0"]
            got = encounter(case(name))
            self.assertAlmostEqual(got["turn_R"] / want["r_stow_R"], 1, 10)
            self.assertAlmostEqual(got["energy_J_kg"] / want["eps_J_per_kg"], 1, 7)
            self.assertAlmostEqual(got["peak_T_K"], want["peak_T_K"], 6)

    def test_atlas_tuned_rows(self):
        data = json.loads((DATA / "atlas_reports.json").read_text())
        for i in ("1", "2"):
            row = data[i]["report"]["tuned"]
            got = encounter(Params.from_atlas(row["params"]), thermal=False)
            self.assertEqual(got["status"], row["status"])
            self.assertAlmostEqual(got["turn_R"] / row["stow"], 1, 10)
            self.assertAlmostEqual(got["energy_J_kg"] / row["energy"], 1, 7)


class Integration(unittest.TestCase):
    def test_independent_integrator(self):
        p = case("A")
        t, y, _ = to_turn(p, Law(), 1e-12)
        t2, y2, residual = rk4_turn(p, Law(), 0.01)
        self.assertAlmostEqual(t2 / t, 1, 6)
        self.assertAlmostEqual(np.hypot(*y2[:2]) / np.hypot(*y[:2]), 1, 7)
        self.assertLess(residual, 1e-8)

    def test_orbit_conserved_after_stow(self):
        from scipy.integrate import solve_ivp
        from atlas.evidence.trajectory import elements, rhs
        p = case("A")
        out = encounter(p, thermal=False)
        y = np.array(out["state"])
        s = solve_ivp(rhs(p, Law(), lambda t: 0.0), (0, out["period_d"] * 86400), y, method="DOP853",
                      rtol=1e-11, atol=1e-6)
        self.assertAlmostEqual(elements(p, s.y[:, -1])["energy_J_kg"] / out["energy_J_kg"], 1, 7)
        np.testing.assert_allclose(s.y[:2, -1], y[:2], rtol=1e-5, atol=1e-6 * p.R)

    def test_stow_assumptions(self):
        p = case("A")
        turn = to_turn(p, Law())
        status = lambda **kw: encounter(p, stow=Stow(**kw), turn=turn, thermal=False)["status"]
        self.assertEqual(status(), "bound")
        self.assertEqual(status(delay_s=1), "clearance")
        self.assertEqual(status(ramp_s=5), "clearance")


class Sealed(unittest.TestCase):
    def test_sealed_files_match_their_hashes(self):
        import hashlib
        listed = [l.split() for l in (DATA / "PREREG.txt").read_text().splitlines()]
        names = {"predictions.json": "prereg_predictions.json"}
        checked = 0
        for parts in listed:
            if len(parts) == 2:
                digest, name = parts
                stored = DATA / names.get(name, "prereg_" + name + ".txt")
                self.assertEqual(hashlib.sha256(stored.read_bytes()).hexdigest(), digest)
                checked += 1
        self.assertEqual(checked, 4)


class Verdicts(unittest.TestCase):
    def test_axes_do_not_imply_each_other(self):
        n = vd.numerical(ran=True, converged=True, independent_match=True,
                         preregistered_at="2026-01-01", compared_at="2026-01-02")
        self.assertEqual(n, vd.Verdict.INDEPENDENTLY_REPRODUCED)
        self.assertEqual(vd.model_validity(), vd.Verdict.UNTESTED)
        self.assertEqual(vd.engineering(), vd.Verdict.UNTESTED)

    def test_rules(self):
        late = vd.numerical(ran=True, converged=True, independent_match=True,
                            preregistered_at="2026-01-02", compared_at="2026-01-01")
        self.assertEqual(late, vd.Verdict.NUMERICALLY_CONSISTENT)
        self.assertEqual(vd.numerical(ran=True, converged=True, outcome_flips=True), vd.Verdict.NUMERICAL_ARTIFACT)
        self.assertEqual(vd.numerical(ran=True), vd.Verdict.INSUFFICIENT_EVIDENCE)
        self.assertEqual(vd.model_validity(tested=True, violations=["x"]), vd.Verdict.PHYSICALLY_INCONSISTENT)
        self.assertEqual(vd.claim(tested=True, fails_at_measured_inputs=True), vd.Verdict.REJECTED)
        self.assertEqual(vd.claim(), vd.Verdict.UNTESTED)
        self.assertEqual(vd.model_validity(tested=True, flips_within_uncertainty=True),
                         vd.Verdict.SENSITIVE_TO_ASSUMPTIONS)
        self.assertEqual(vd.model_validity(tested=True), vd.Verdict.INSUFFICIENT_EVIDENCE)


class Sampling(unittest.TestCase):
    def test_wilson(self):
        lo, hi = unc.wilson(0, 100)
        self.assertAlmostEqual(lo, 0, 12)
        self.assertAlmostEqual(hi, 0.03699, 4)
        self.assertAlmostEqual(sum(unc.wilson(50, 100)), 1, 12)

    def test_monte_carlo_resumes_and_replays(self):
        p, sig = case("A"), {"light_scale": 1e-3}
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.jsonl"), os.path.join(d, "b.jsonl")
            unc.monte_carlo(p, sig, 4, 5, a, chunk=2)
            resumed = unc.monte_carlo(p, sig, 8, 5, a, chunk=2)
            fresh = unc.monte_carlo(p, sig, 8, 5, b, chunk=2)
            self.assertEqual(resumed["counts"], fresh["counts"])
            with self.assertRaises(ValueError):
                unc.monte_carlo(p, sig, 4, 6, a, chunk=2)

    @SLOW
    def test_window_is_narrow(self):
        b = unc.boundaries(case("A"))
        self.assertLess(b["window_percent"], 0.3)


@SLOW
class Adversarial(unittest.TestCase):
    def test_no_numerical_artifact_in_case_A(self):
        from atlas.evidence import adversarial as adv
        a = adv.numerical_artifacts(case("A"))
        self.assertFalse(a["outcome_flips"])
        self.assertTrue(a["converged"])

    def test_graphene_does_not_support_assumed_optics(self):
        from atlas.evidence import adversarial as adv
        self.assertTrue(adv.material_check(Params())["contradicts"])
        heavy = Params(density_mg_m2=50, absorption=0.1)
        self.assertFalse(adv.material_check(heavy)["contradicts"])


@SLOW
class Api(unittest.TestCase):
    def test_assess_accepts_atlas_params(self):
        from atlas.evidence.api import assess
        data = json.loads((DATA / "atlas_reports.json").read_text())
        out = assess(data["1"]["report"]["tuned"]["params"])
        self.assertEqual(out["status"], "bound")
        self.assertEqual(out["verdicts"]["engineering"], "REJECTED")
        self.assertIn("stow over 5 s", out["assumptions_that_flip_it"])


if __name__ == "__main__":
    unittest.main()
