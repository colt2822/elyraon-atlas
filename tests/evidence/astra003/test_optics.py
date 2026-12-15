import unittest
import numpy as np

from atlas.evidence.astra003 import optics as o


def _slab_rt_airy(lam_um, n, d_nm, theta_deg, pol):
    lam = np.asarray(lam_um, dtype=float)
    n = np.asarray(n, dtype=complex)
    theta = np.deg2rad(float(theta_deg))
    sin0 = np.sin(theta)
    cos0 = np.cos(theta)
    cos1 = np.sqrt(1.0 - (sin0 / n) ** 2)
    cos1 = np.where(np.real(cos1) < 0.0, -cos1, cos1)

    eta0 = cos0 if pol == "s" else 1.0 / cos0
    eta1 = n * cos1 if pol == "s" else n / cos1
    eta2 = eta0 + 0.0j

    r01 = (eta0 - eta1) / (eta0 + eta1)
    r12 = (eta1 - eta2) / (eta1 + eta2)
    t01 = 2.0 * eta0 / (eta0 + eta1)
    t12 = 2.0 * eta1 / (eta1 + eta2)

    delta = (2.0 * np.pi / lam) * n * cos1 * (d_nm * 1e-3)
    q = np.exp(1j * delta)
    q2 = q ** 2
    den = 1.0 + r01 * r12 * q2
    r = (r01 + r12 * q2) / den
    t = t01 * t12 * q / den

    R = np.abs(r) ** 2
    T = (np.real(eta2) / np.real(eta0)) * np.abs(t) ** 2
    return R, T


class TestOptics(unittest.TestCase):
    def test_analytical_matched_boundary_layer(self):
        lam = np.array([0.5, 1.0, 2.0])
        n = np.ones_like(lam, dtype=complex)
        layers = [("film", n, 137.0)]
        for theta in (0.0, 30.0, 45.0):
            for pol in ("s", "p"):
                R, T = o.tmm(lam, layers, theta, pol)
                np.testing.assert_allclose(R, 0.0, atol=1e-12)
                np.testing.assert_allclose(T, 1.0, atol=1e-12)

    def test_passive_lossy_slab_against_independent_airy(self):
        lam = np.array([0.45, 0.8, 1.33, 2.0])
        n = np.full_like(lam, 1.8 + 0.12j, dtype=complex)
        d_nm = 90.0
        layers = [("film", n, d_nm)]
        for theta in (0.0, 35.0):
            for pol in ("s", "p"):
                R, T = o.tmm(lam, layers, theta, pol)
                Ra, Ta = _slab_rt_airy(lam, n, d_nm, theta, pol)
                np.testing.assert_allclose(R, Ra, rtol=1e-11, atol=1e-12)
                np.testing.assert_allclose(T, Ta, rtol=1e-11, atol=1e-12)
                A = 1.0 - R - T
                self.assertTrue(np.all(A >= -1e-12))
                self.assertTrue(np.all(R + T <= 1.0 + o.PASSIVITY_TOL))

    def test_quarter_wave_layer(self):
        lam = np.array([1.0])
        n = np.array([2.0 + 0.0j])
        layers = [("film", n, 125.0)]
        expected_R = ((2.0 ** 2 - 1.0) / (2.0 ** 2 + 1.0)) ** 2
        for pol in ("s", "p"):
            R, T = o.tmm(lam, layers, 0.0, pol)
            np.testing.assert_allclose(R, expected_R, rtol=1e-12, atol=1e-12)
            np.testing.assert_allclose(T, 1.0 - expected_R, rtol=1e-12, atol=1e-12)

    def test_graphene_absorbance_pi_alpha(self):
        lam = np.array([1.0])
        layers = [("sheet", o.Y_GRAPHENE)]
        R, T = o.tmm(lam, layers, 0.0, "s")
        A = float(1.0 - R[0] - T[0])
        self.assertLess(abs(A - np.pi * o.ALPHA), 0.0008)
        self.assertGreater(A, 0.0)

    def test_energy_nonnegative_all_catalog_stacks(self):
        cat = o.load_catalog()
        lam = np.geomspace(o.LAM_MIN_UM, o.LAM_MAX_UM, 31)
        stacks = list(cat["stacks"]) + list(cat.get("hypothetical_bounds", []))
        for stack in stacks:
            layers = o.build_layers(stack, cat, lam)
            for theta in o.ANGLES_DEG:
                for pol in ("s", "p"):
                    with self.subTest(stack=stack["name"], theta=theta, pol=pol):
                        R, T = o.tmm(lam, layers, theta, pol)
                        A = 1.0 - R - T
                        self.assertTrue(np.all(np.isfinite(R)))
                        self.assertTrue(np.all(np.isfinite(T)))
                        self.assertTrue(np.all(R >= -1e-14))
                        self.assertTrue(np.all(T >= -1e-14))
                        self.assertTrue(np.all(A >= -1e-12))
                        self.assertTrue(np.all(R + T <= 1.0 + o.PASSIVITY_TOL))
                        self.assertTrue(np.all(A <= 1.0 + 1e-12))

    def test_mass_sums(self):
        cat = o.load_catalog()
        stack = next(s for s in cat["stacks"] if s["name"] == "graphene_1L")
        m = o.stack_areal_mass_mg_m2(stack, cat)
        self.assertEqual(m["film_only"], m["film"])
        self.assertAlmostEqual(
            m["total"],
            m["film"] + m["payload"] + m["hardware"] + m["coating"],
            places=12,
        )
        self.assertGreater(m["total"], 0.0)
        self.assertGreaterEqual(m["film"], 0.0)

    def test_doppler_sign(self):
        cat = o.load_catalog()
        lam = np.geomspace(o.LAM_MIN_UM, o.LAM_MAX_UM, 31)
        weight = o.planck_weight(lam, cat["star"]["T_eff_K"])
        stack = next(s for s in cat["stacks"] if s["name"] == "graphene_1L")

        base = o.band_optics(lam, weight, stack, cat, 0.0, 0.0)
        plus = o.band_optics(lam, weight, stack, cat, 0.0, 0.05)
        minus = o.band_optics(lam, weight, stack, cat, 0.0, -0.05)

        self.assertLess(plus["doppler_D"], 1.0)
        self.assertGreater(minus["doppler_D"], 1.0)
        self.assertLess(plus["eta"], base["eta"])
        self.assertGreater(minus["eta"], base["eta"])

    def test_thermal_temperature_not_below_zero(self):
        self.assertEqual(o.equilibrium_temperature(-1e-12, 1000.0, 1.0), 0.0)
        self.assertGreaterEqual(o.equilibrium_temperature(0.5, 1000.0, 1.0), 0.0)
        with self.assertRaises(ValueError):
            o.equilibrium_temperature(-1e-3, 1000.0, 1.0)


if __name__ == "__main__":
    unittest.main()
