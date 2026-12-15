"""Tests for the ASTRA003 screening mechanism module (screening only)."""
import json
import math
import unittest
from pathlib import Path

import numpy as np

from atlas.evidence import kernel
from atlas.evidence.astra003 import mechanisms

REPORT = (Path(__file__).resolve().parents[1]
          / "atlas" / "evidence" / "astra003" / "reports" / "mechanisms.json")
NOMINAL_PERIOD_S = 1.0e6


class SpecsTest(unittest.TestCase):
    def test_spec_names_and_modes(self):
        specs = mechanisms._specs()
        self.assertEqual(len(specs), 6)
        by_name = {name: (mode, meta) for name, mode, meta in specs}
        self.assertIn("baseline", by_name)
        self.assertIn("drift_0.1deg_per_orbit", by_name)
        self.assertEqual(by_name["baseline"][0], "baseline")
        self.assertEqual(by_name["drift_0.1deg_per_orbit"][0], "drift")

    def test_drift_is_in_degrees_not_radians(self):
        by_name = {name: meta for name, _mode, meta in mechanisms._specs()}
        drift = by_name["drift_0.1deg_per_orbit"]["drift"]
        self.assertEqual(mechanisms.DRIFT_DEG_PER_ORBIT, 0.1)
        self.assertEqual(drift, mechanisms.DRIFT_DEG_PER_ORBIT)
        self.assertNotAlmostEqual(drift, math.radians(0.1), places=6)


class LightParamsTest(unittest.TestCase):
    target_r = 5.20

    def setUp(self):
        self.p = mechanisms._base(self.target_r)
        self.r = self.target_r * self.p.R
        self.y = np.array([self.r, 0.0, 0.0, 0.0])
        self.meta = {
            "ramp_s": mechanisms.EDGE_RAMP,
            "law": mechanisms.BASE_LAW,
            "target_deg": 90.0,
            "drift": mechanisms.DRIFT_DEG_PER_ORBIT,
            "period": NOMINAL_PERIOD_S,
        }

    def test_starts_at_actual_kernel_angle(self):
        q = mechanisms._light_params(self.p, "drift", self.meta, 0.0, self.y)
        self.assertIsNotNone(q)
        pp = q[0]
        expected = math.degrees(float(kernel.pitch_angle(self.p, self.r)))
        self.assertAlmostEqual(pp.pitch_deg, expected, places=9)
        # The kernel angle at 5.20 R differs from the raw stow pitch_deg.
        self.assertNotAlmostEqual(pp.pitch_deg, self.p.pitch_deg, places=3)
        self.assertNotAlmostEqual(pp.pitch_deg, 90.0, places=3)

    def test_drift_after_ramp_plus_one_period(self):
        t = self.meta["ramp_s"] + NOMINAL_PERIOD_S
        q = mechanisms._light_params(self.p, "drift", self.meta, t, self.y)
        self.assertIsNotNone(q)
        pp = q[0]
        self.assertAlmostEqual(pp.pitch_deg, 90.1, places=9)
        self.assertEqual(q[2], 1.0)


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(REPORT.read_text())

    def test_all_twelve_cases_simulated_without_errors(self):
        cases = self.data["cases"]
        self.assertEqual(len(cases), 12)
        self.assertEqual(self.data["error_count"], 0)
        for case in cases:
            status = case.get("status")
            self.assertNotEqual(status, "error", case)
            self.assertNotEqual(status, "no_turn_or_error", case)
            self.assertNotEqual(status, "skipped_time_budget", case)

    def test_twenty_orbit_control_cases(self):
        control = [c for c in self.data["cases"]
                   if c.get("mechanism") == "baseline"]
        self.assertEqual(len(control), 2)
        got = sorted(c["target_R"] for c in control)
        want = sorted(mechanisms.TARGETS_R)
        self.assertEqual(len(got), len(want))
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places=6)
        for case in control:
            self.assertIs(case.get("reached_20_periods"), True, case)
            self.assertGreaterEqual(case["periods_elapsed"], 20.0 - 1e-9)
            self.assertGreaterEqual(case["revolutions_completed"],
                                    20 * (1.0 - 1e-6))


if __name__ == "__main__":
    unittest.main()
