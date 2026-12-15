import math, unittest
from atlas.interstellar import *
from atlas.validation import ORIGINAL, replay


class Missions(unittest.TestCase):
    def test_paper(self):
        b = benchmark()
        self.assertAlmostEqual(b["integral"], 0.299, 4)
        self.assertAlmostEqual(b["speed"], 13137.09, 2)
        self.assertLess(abs(b["percent"]), 2)
        self.assertAlmostEqual(radial(1, 1, 4e-6), radial(1, 1, 1e-6) / 2)

    def test_relativistic(self):
        r = legacy_mission({"speed": 20})
        self.assertAlmostEqual(r["mass"], 86)
        self.assertAlmostEqual(r["sigma"], 0.86)
        self.assertAlmostEqual(r["years"], 21.8)
        self.assertAlmostEqual(r["proper"] / r["years"], math.sqrt(0.96))
        self.assertAlmostEqual(r["energy"] / (0.086 * C**2), 1 / math.sqrt(0.96) - 1)

    def test_gravity(self):
        for k in STARS:
            r = legacy_mission({"star": k, "drive": "coast"})
            self.assertAlmostEqual(r["speed"], r["encounter"]["exit"], 5)
            self.assertEqual(r["mass"], 1)
            self.assertLess(r["encounter"]["workError"], 1e-8)

    def test_work(self):
        f = LegacyFlight(legacy_params(dict(pitch=0)))
        e = f.trajectory(6, 0)
        expected = 1 - 2 * f.k * (integral(e["closest"]) - integral(START))
        self.assertAlmostEqual(e["energyRatio"], expected, 8)
        self.assertLess(e["workError"], 1e-8)
        self.assertEqual(e["path"][151][-1], 0)

    def test_outcomes(self):
        self.assertEqual(
            legacy_mission(dict(offset=0.1, speed=20))["encounter"]["status"], "impact"
        )
        self.assertEqual(
            legacy_mission(dict(limit=100))["encounter"]["status"], "overheat"
        )
        self.assertEqual(
            legacy_mission(dict(absorption=0))["encounter"]["temperature"], 0
        )

    def test_grid(self):
        r = legacy_mission({}, True)
        s = r["search"]
        self.assertEqual(s["tested"], 4096)
        self.assertLess(s["best"]["exit"], r["encounter"]["exit"])
        self.assertGreaterEqual(s["best"]["closest"], 5)
        self.assertLess(s["refinementError"], 1e-7)
        self.assertLess(s["gridError"], 0.002)
        self.assertIsNone(
            legacy_mission(
                dict(limit=100, absorption=10000, emissivity=0.01), True
            )["search"]["best"]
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


class RelativisticMission(unittest.TestCase):
    def test_default_mission13_flyby(self):
        r = mission({})
        e = r["encounter"]
        self.assertEqual(r["model"], "relativistic-v1")
        self.assertEqual(e["status"], "flyby")
        self.assertAlmostEqual(e["exit"], 1303.607, 3)
        self.assertAlmostEqual(e["stow"], 5.4162338576, 6)
        self.assertAlmostEqual(e["closest"], 5.4162338576, 6)
        self.assertAlmostEqual(e["temperature"], 220.055955, 4)
        self.assertLess(e["workError"], 1e-9)
        self.assertAlmostEqual(r["years"], 99.88149, 4)

    def test_matches_validation_replay(self):
        r = mission({})
        ref = replay(ORIGINAL)
        e = r["encounter"]
        self.assertEqual(r["params"], ORIGINAL)
        self.assertEqual(e["status"], ref["status"])
        self.assertAlmostEqual(e["stow"], ref["stow"], 6)
        self.assertAlmostEqual(e["closest"], ref["closest"], 6)
        self.assertAlmostEqual(e["exit"], ref["exit"], 5)
        self.assertAlmostEqual(e["temperature"], ref["peak"], 4)
        self.assertAlmostEqual(e["peakAcceleration"], ref["peakAcceleration"], delta=0.2)
        self.assertAlmostEqual(r["years"], ref["years"], delta=0.002)

    def test_energy_work_and_coast(self):
        e = mission({})["encounter"]
        self.assertLess(e["workError"], 1e-9)
        self.assertEqual(e["path"][151][4:], [0.0, 0.0])
        r = mission({"drive": "coast", "offset": 6})
        e = r["encounter"]
        self.assertAlmostEqual(e["exit"], r["speed"], 5)
        self.assertLess(e["workError"], 1e-10)
        self.assertTrue(all(row[4] == row[5] == 0 for row in e["path"]))

    def test_search_final_trajectories_are_relativistic(self):
        r = mission({}, True)
        s = r["search"]
        self.assertIsNotNone(s["best"])
        b = s["best"]
        q = r["params"] | {
            "offset": b["offset"],
            "pitch": b["pitch"],
            "exponent": 0,
        }
        e = mission(q)["encounter"]
        self.assertEqual(e["status"], b["status"])
        self.assertAlmostEqual(e["energyRatio"], b["energyRatio"], 6)
        self.assertLess(e["workError"], 1e-6)
