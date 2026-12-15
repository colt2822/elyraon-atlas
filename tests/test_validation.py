import unittest, math
from atlas.validation import ORIGINAL, force_checks, polar, replay, delay_test
from atlas.interstellar import C, Flight, disk
from atlas.radiation import radiation


class Validation(unittest.TestCase):
    def test_tensor_against_rays(self):
        checks = force_checks()
        self.assertEqual(checks["count"], 405)
        self.assertLess(checks["worst"], 1e-10)

    def test_stationary_disk(self):
        f = Flight(ORIGINAL)
        for d in (5, 50, 500):
            a, b, q = radiation(d, 0, 0, 0, f.flux, f.sigma, 0)
            self.assertAlmostEqual(
                a / (4 * f.flux * disk(1 / d) / (3 * f.sigma * C)), 1, 12
            )
            self.assertEqual((b, q), (0, 0))

    def test_collinear_beam(self):
        for beta in (-0.99, -0.05, 0, 0.05, 0.99):
            d = 1e8
            a, b, q = radiation(d, beta, 0, 0, d * d, 1, 0.1)
            shift = (1 - beta) / (1 + beta)
            self.assertAlmostEqual(q / (0.1 * shift), 1, 10)
            self.assertAlmostEqual(a * C / (1.9 * shift * (1 - beta**2) ** 1.5), 1, 10)

    def test_delay_report(self):
        import json
        from atlas.validation import combined

        result = combined(polar(ORIGINAL, 5.2))
        self.assertEqual(
            json.loads(json.dumps(result, allow_nan=False))["counts"], [27, 16]
        )

    def test_invalid(self):
        for v, t in [(0, math.pi / 2), (1, 0), (float("nan"), 0)]:
            with self.assertRaises(ValueError):
                radiation(5, v, 0, t, 1, 1, 0)

    def test_mission13(self):
        r = replay(ORIGINAL)
        self.assertEqual(r["status"], "flyby")
        self.assertAlmostEqual(r["exit"], 1303.607, 2)
        self.assertLess(r["stowDelta"], 1e-7)

    def test_selected(self):
        p = polar(ORIGINAL, 5.01)
        r = replay(p)
        self.assertEqual(r["status"], "bound")
        self.assertAlmostEqual(r["years"], 97.02336, 4)
        self.assertLess(r["closure"], 10)
        self.assertEqual(delay_test(p, 1)["status"], "clearance")
        self.assertEqual(delay_test(polar(ORIGINAL, 5.2), 2)["status"], "bound")
        self.assertEqual(replay(p | dict(absorption=2000))["status"], "overheat")


class Holdout(unittest.TestCase):
    def test_disjoint(self):
        from atlas.discovery import discover
        import math

        rows = [
            [i / 100, math.exp(i / 100), 0, 0, math.exp(i / 100), 0, 0]
            for i in range(101)
        ]
        a = discover(rows)
        self.assertEqual(a["split"], "blocked")
        rows[-3][4] += 1
        b = discover(rows)
        self.assertEqual(a["exponent"], b["exponent"])
        self.assertGreater(b["error"], a["error"])
        rows[3][0] += 0.01
        self.assertEqual(discover(rows)["status"], "insufficient")
