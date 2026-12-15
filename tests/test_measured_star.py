import math
import unittest
import dataclasses

from atlas.interstellar import mission
from atlas.evidence.astra003.system import FROZEN, companion_extra
from atlas.evidence.trajectory import encounter


class TestMeasuredStar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = mission({"star": "A21"})
        cls.r_default = mission({})
        cls.p = FROZEN.star("akeson2021")
        cls.p = dataclasses.replace(cls.p, R_ref_sun=cls.p.R_sun)
        cls.ref = encounter(cls.p)

    def test_top_level_flags(self):
        self.assertEqual(self.r["catalog"], "akeson2021")
        self.assertIs(self.r["measured"], True)
        self.assertIs(self.r["mission13"], False)

    def test_star_luminosity_and_sigma(self):
        star = self.r["star"]
        lum = star["L"]["value"]
        sigma = star["L"]["sigma"]
        self.assertAlmostEqual(lum, 1.5059, delta=1e-4)
        self.assertAlmostEqual(sigma, 0.015, delta=1e-4)

    def test_distance_and_encounter(self):
        self.assertAlmostEqual(self.r["distance"], 4.344, delta=1e-2)
        enc = self.r["encounter"]
        self.assertEqual(enc["status"], "flyby")
        self.assertAlmostEqual(enc["exit"], self.ref["v_inf_kms"], delta=1e-4)

    def test_frozen_default_mission(self):
        self.assertAlmostEqual(self.r_default["distance"], 4.36, delta=1e-2)
        self.assertAlmostEqual(
            self.r_default["encounter"]["exit"], 1303.60652, delta=1e-4
        )

    def test_companion_light_sign(self):
        state = [5.01 * self.p.R, 0.0, 0.0, 0.0]
        for orient in (1, -1):
            acc = companion_extra(self.p, orient, light_on=True)(0, state)
            self.assertTrue(all(math.isfinite(x) for x in acc))
            self.assertLess(acc[0] * orient, 0.0)
            self.assertGreater(abs(acc[0]), 0.0)


if __name__ == "__main__":
    unittest.main()
