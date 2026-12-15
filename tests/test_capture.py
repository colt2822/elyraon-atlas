import unittest, math
from atlas.capture import BASE, current_investigation, investigate, verify
from atlas.interstellar import legacy_mission


class Capture(unittest.TestCase):
    def test_mission12(self):
        r = legacy_mission(BASE)
        e = r["encounter"]
        self.assertAlmostEqual(e["closest"], 5.33019676, 6)
        self.assertAlmostEqual(e["stow"], 11.787057, 5)
        self.assertAlmostEqual(e["periodDays"], 3.74477, 5)
        self.assertTrue(verify(r["params"], e)["passed"])
        self.assertLess(math.dist(e["path"][150][1:3], e["path"][-1][1:3]), 1e-8)

    def test_post_stow_clearance(self):
        for speed, b, t in [
            (4, 5.804761904761904, 21.825396825396822),
            (3, 11.509523809523808, 31.98412698412698),
        ]:
            r = legacy_mission(dict(speed=speed, offset=b, pitch=t), True)
            e = r["encounter"]
            self.assertGreater(e["stow"], 5)
            self.assertLess(e["closest"], 5)
            self.assertEqual(e["status"], "clearance violation")
            self.assertGreaterEqual(r["search"]["best"]["closest"], 5)

    def test_research(self):
        r = investigate()
        self.assertLess(r["years"], 100)
        self.assertEqual(r["mass"], 86)
        self.assertEqual(r["params"]["limit"], 450)
        a = r["research"]
        self.assertEqual(len(a["cases"]), 27)
        self.assertLess(a["fastest"]["years"], r["years"])
        for c in a["cases"]:
            self.assertTrue(c["check"]["passed"])
            self.assertGreaterEqual(c["closest"], 5)
            self.assertLess(c["captureYears"], 100)
            self.assertLess(c["peak"], 450)
        e = r["encounter"]
        self.assertGreater(e["temperature"], e["path"][150][4])
        self.assertGreaterEqual(e["temperature"], max(row[4] for row in e["path"]))
        self.assertEqual(
            legacy_mission(r["params"] | dict(limit=219))["encounter"]["status"],
            "overheat",
        )

    def test_current_investigation(self):
        legacy = investigate()
        r = current_investigation(legacy)
        self.assertEqual(r["model"], "relativistic-v1")
        self.assertEqual(r["params"], legacy["params"])
        self.assertNotIn("research", r)
        self.assertEqual(r["historical"]["model"], "legacy-v4")
        self.assertEqual(r["historical"]["params"], legacy["params"])
        self.assertLess(r["historical"]["years"], 100)
        self.assertEqual(r["historical"]["status"], "bound energy")
        self.assertEqual(r["encounter"]["status"], "flyby")
        self.assertAlmostEqual(r["encounter"]["exit"], 1303.607, 3)
