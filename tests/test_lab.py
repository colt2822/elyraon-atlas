import math, unittest
from atlas.lab import run
from atlas.search import optimize
from atlas.discovery import discover


class Physics(unittest.TestCase):
    def test_circle(self):
        r = run({"speed": 1, "tilt": 90})
        self.assertEqual(r["law"]["status"], "insufficient")
        samples = r["orbit"]["samples"]
        self.assertAlmostEqual(samples[180][3], 1)
        self.assertAlmostEqual(samples[-1][1], 1)
        self.assertAlmostEqual(samples[0][8], -2 * math.pi**2)

    def test_gravity(self):
        r = run({})
        self.assertAlmostEqual(r["law"]["exponent"], -2, 6)
        self.assertAlmostEqual(r["law"]["coefficient"], 4 * math.pi**2, 5)
        for field in ("energyDrift", "momentumDrift"):
            self.assertLess(r["orbit"][field], 1e-9)

    def test_different_law(self):
        # x=exp(t) gives acceleration equal to position.
        rows = [
            [k / 100, math.exp(k / 100), 0, 0, math.exp(k / 100), 0, 0]
            for k in range(101)
        ]
        self.assertAlmostEqual(discover(rows)["exponent"], 1, 7)

    def test_reference_transfer(self):
        r = optimize(dict(mass=1, radius=1, target=1.524))
        self.assertAlmostEqual(r["days"], 258.91, 2)
        self.assertAlmostEqual(r["delta"], 2.946, 3)
        self.assertLess(r["miss"], 1e-10)
        self.assertLess(r["check"], 1e-10)

    def test_numerical_arrival(self):
        for start, target, m in [(1, 1.524, 1), (1.524, 1, 2), (1, 1, 1)]:
            p = dict(mass=m, radius=start, target=target)
            r = optimize(p)
            rows = run(dict(p, speed=r["speed"], years=r["days"] / 365.25))["orbit"][
                "samples"
            ]
            self.assertAlmostEqual(rows[-1][1], -target, 7)
            self.assertAlmostEqual(rows[-1][2], 0, 7)

    def test_invalid(self):
        for p in [
            dict(speed=1.5),
            dict(mass=True),
            dict(x=2),
            dict(years=float("nan")),
        ]:
            with self.assertRaises(ValueError):
                run(p)
