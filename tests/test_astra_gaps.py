import unittest

from atlas.evidence.astra003 import gaps


class TestAstraGaps(unittest.TestCase):
    def _stack(self, name="same", film=0.76, hardware=0.09, coating=0.0,
               payload=0.01, R=0.9999, A=0.0001, T=0.0, flux=2.5e6):
        total = film + hardware + coating + payload
        return {
            "name": name,
            "band": {"R": R, "A": A, "T": T},
            "areal_mass_mg_m2": {
                "film": film,
                "hardware": hardware,
                "coating": coating,
                "payload": payload,
                "total": total,
            },
            "temperature_K_at_5R": {
                "flux_W_m2": flux,
                "eps_1.0": 1.0,
            },
        }

    def test_same_as_reference_budget_is_one_gram(self):
        stack = self._stack()
        screen = gaps.optical_stack_screen(stack, gaps.T_REF, 1.9999, 0.86)

        self.assertAlmostEqual(
            screen["payload_budget_g_at_100000m2"], 1.0, places=9)
        self.assertAlmostEqual(
            screen["payload_current_g_at_100000m2"], 1.0, places=9)
        self.assertTrue(screen["payload_budget_covers_current"])
        self.assertAlmostEqual(screen["flux_scale_vs_reference"], 1.0)

    def test_doubling_film_roughly_doubles_required_R(self):
        base = gaps.optical_stack_screen(
            self._stack(film=0.76), gaps.T_REF, 2.0, 0.86)
        doubled = gaps.optical_stack_screen(
            self._stack(film=1.52), gaps.T_REF, 2.0, 0.86)

        base_rmin = base["R_min_from_required_ratio_times_actual_total"]
        doubled_rmin = doubled["R_min_from_required_ratio_times_actual_total"]
        self.assertGreater(doubled_rmin, base_rmin)
        ratio = doubled_rmin / base_rmin
        self.assertGreater(ratio, 1.5)
        self.assertLess(ratio, 2.5)

    def test_absorbed_fraction_veto_independent_of_force(self):
        low_force = gaps.optical_stack_screen(
            self._stack(R=0.99, A=0.01, T=0.0),
            gaps.T_REF, 1.0, 0.86)
        high_force = gaps.optical_stack_screen(
            self._stack(R=0.99, A=0.01, T=0.0),
            gaps.T_REF, 10.0, 0.86)

        self.assertFalse(low_force["thermal_screen_pass"])
        self.assertFalse(high_force["thermal_screen_pass"])
        self.assertAlmostEqual(
            low_force["thermal_absorptance_limit_450K_eps1_two_sided"],
            high_force["thermal_absorptance_limit_450K_eps1_two_sided"])

    def test_missing_band_and_mass_are_invalid(self):
        missing_band = self._stack()
        del missing_band["band"]
        with self.assertRaises(KeyError):
            gaps.optical_stack_screen(
                missing_band, gaps.T_REF, 2.0, 0.86)

        missing_mass = self._stack()
        del missing_mass["areal_mass_mg_m2"]["payload"]
        with self.assertRaises(KeyError):
            gaps.optical_stack_screen(
                missing_mass, gaps.T_REF, 2.0, 0.86)

    def test_ideal_mass_ratio_is_monotone(self):
        exhaust = 0.1
        betas = (0.01, 0.05, 0.2)
        ratios = [gaps.ideal_mass_ratio(beta, exhaust) for beta in betas]

        for lower, higher in zip(ratios, ratios[1:]):
            self.assertGreater(higher, lower)

        self.assertGreater(
            gaps.ideal_mass_ratio(0.1, 0.03),
            gaps.ideal_mass_ratio(0.1, 0.1))

    def test_real_optics_has_expected_arrays_and_all_years(self):
        optics = gaps.load_optics()
        report = gaps.evaluate(optics)

        self.assertEqual(len(report["arrays"]["stacks"]["stacks"]), 8)
        self.assertEqual(
            len(report["arrays"]["hypothetical_bounds"]["stacks"]), 3)

        for array_name in gaps.ARRAYS:
            array = report["arrays"][array_name]
            self.assertTrue(array["stacks"])
            for stack in array["stacks"]:
                self.assertGreater(stack["flux_W_m2"], 0.0)
                self.assertGreater(
                    stack["areal_mass_mg_m2"]["total"], 0.0)

            for years in gaps.TARGETS:
                key = str(years)
                self.assertIn(key, report["targets"])
                self.assertIn(key, array["screens"])
                self.assertEqual(
                    array["screens"][key]["counts"]["total_stacks"],
                    len(array["stacks"]))


if __name__ == "__main__":
    unittest.main()
