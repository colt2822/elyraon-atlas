import math, unittest
from atlas.interstellar import *


class Missions(unittest.TestCase):
    def test_paper(self):
        b = benchmark()
        self.assertAlmostEqual(b["integral"], 0.299, 4)
        self.assertAlmostEqual(b["speed"], 13137.09, 2)
        self.assertLess(abs(b["percent"]), 2)
        self.assertAlmostEqual(radial(1, 1, 4e-6), radial(1, 1, 1e-6) / 2)

    def test_relativistic(self):
        r = mission({"speed": 20})
        self.assertAlmostEqual(r["mass"], 86)
        self.assertAlmostEqual(r["sigma"], 0.86)
        self.assertAlmostEqual(r["years"], 21.8)
        self.assertAlmostEqual(r["proper"] / r["years"], math.sqrt(0.96))
        self.assertAlmostEqual(r["energy"] / (0.086 * C**2), 1 / math.sqrt(0.96) - 1)

    def test_gravity(self):
        for k in STARS:
            r = mission({"star": k, "drive": "coast"})
            self.assertAlmostEqual(r["speed"], r["encounter"]["exit"], 5)
            self.assertEqual(r["mass"], 1)
            self.assertLess(r["encounter"]["workError"], 1e-8)

    def test_work(self):
        f = Flight(params(dict(pitch=0)))
        e = f.trajectory(6, 0)
        expected = 1 - 2 * f.k * (integral(e["closest"]) - integral(START))
        self.assertAlmostEqual(e["energyRatio"], expected, 8)
        self.assertLess(e["workError"], 1e-8)
        self.assertEqual(e["path"][151][-1], 0)

    def test_outcomes(self):
        self.assertEqual(
            mission(dict(offset=0.1, speed=20))["encounter"]["status"], "impact"
        )
        self.assertEqual(mission(dict(limit=100))["encounter"]["status"], "overheat")
        self.assertEqual(mission(dict(absorption=0))["encounter"]["temperature"], 0)

    def test_grid(self):
        r = mission({}, True)
        s = r["search"]
        self.assertEqual(s["tested"], 4096)
        self.assertLess(s["best"]["exit"], r["encounter"]["exit"])
        self.assertGreaterEqual(s["best"]["closest"], 5)
        self.assertLess(s["refinementError"], 1e-7)
        self.assertLess(s["gridError"], 0.002)
        self.assertIsNone(
            mission(dict(limit=100, absorption=10000, emissivity=0.01), True)["search"][
                "best"
            ]
        )

    def test_limits(self):
        for p in [
            dict(star="X"),
            dict(drive="x"),
            dict(area=0),
            dict(speed=True),
            dict(limit=float("nan")),
            dict(bad=1),
        ]:
            with self.assertRaises(ValueError):
                mission(p)
