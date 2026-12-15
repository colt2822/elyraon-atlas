import unittest
from dataclasses import replace

import numpy as np

from atlas.evidence.kernel import C, Law, Params, light, temperature
from atlas.evidence.units import Q, DimensionError, audit_equations

FAR = dict(steer_R=1e-30)          # steering corner far inside: sail faces the star
EXACT = ("quad", "tensor", "balance")


class Dimensions(unittest.TestCase):
    def test_model_equations(self):
        self.assertAlmostEqual(audit_equations()["sail_mass_kg"], 0.086, 12)

    def test_incompatible_quantities_raise(self):
        with self.assertRaises(DimensionError):
            Q.of(1, "m") + Q.of(1, "s")
        with self.assertRaises(DimensionError):
            Q.of(1, "N").expect("J")
        with self.assertRaises(DimensionError):
            Q.of(1, "m") ** 0.5


class Limits(unittest.TestCase):
    def test_static_finite_disk(self):
        p = Params(**FAR)
        r = 7 * p.R
        cs = np.sqrt(1 - (p.R / r) ** 2)
        want = (2 - p.absorption) * p.area * 2 * np.pi * p.B * (1 - cs ** 3) / (3 * C)
        for kind in EXACT:
            F = light(p, Law(kind), [r, 0], [0, 0]).force
            self.assertAlmostEqual(F[0] / want, 1, 12)
            self.assertLess(abs(F[1] / want), 1e-12)

    def test_radial_doppler_point_source(self):
        p = Params(**FAR)
        r = 9 * p.R
        for beta in (-0.9, -0.045, 0, 0.045, 0.9):
            a = light(p, Law("point"), [r, 0], [beta * C, 0]).accel[0]
            g = 1 / np.sqrt(1 - beta ** 2)
            want = (2 - p.absorption) * p.area * p.L / (4 * np.pi * r * r * C) * (1 - beta) / (1 + beta)
            self.assertAlmostEqual(p.mass * g ** 3 * a / want, 1, 11)

    def test_static_tilted_point_source(self):
        p = Params(pitch_deg=33)
        r = 3 * p.R
        F = light(p, Law("point"), [r, 0], [0, 0]).force
        a = np.radians(33)
        N = np.array([np.cos(a), np.sin(a), 0])
        want = p.area * p.L / (4 * np.pi * r * r * C) * np.cos(a) * (
            p.absorption * np.array([1, 0, 0]) + 2 * (1 - p.absorption) * np.cos(a) * N)
        np.testing.assert_allclose(F, want, rtol=1e-12, atol=1e-12)


class Relativity(unittest.TestCase):
    def test_three_formulations_and_energy_momentum(self):
        rng = np.random.default_rng(7)
        compared = 0
        for _ in range(60):
            p = Params(absorption=rng.uniform(0, 1))
            r = p.R * 10 ** rng.uniform(0.5, 2.7)
            a, b = rng.uniform(0, 2 * np.pi, 2)
            v = rng.uniform(0, 0.3) * C * np.array([np.cos(b), np.sin(b)])
            pos = r * np.array([np.cos(a), np.sin(a)])
            try:
                q, t, bal = [light(p, Law(n, 16, 32), pos, v) for n in EXACT]
            except ValueError:
                continue                     # tensor refuses two-sided illumination
            if q.min_cos <= 0:
                continue
            compared += 1
            size = np.linalg.norm(q.force)
            np.testing.assert_allclose(t.force, q.force, atol=1e-13 * size)
            np.testing.assert_allclose(bal.force, q.force, atol=1e-13 * size)
            np.testing.assert_allclose(bal.accel, q.accel, atol=1e-10 * np.linalg.norm(q.accel))
            self.assertAlmostEqual(bal.absorbed / q.absorbed, 1, 10)
            # constant rest mass: dE/dt computed photon by photon equals F.v
            self.assertLess(abs(bal.power - bal.force[:2] @ v) / (size * C), 1e-12)
        self.assertGreater(compared, 30)

    def test_first_order_differs_at_second_order(self):
        p = Params(**FAR)
        err = []
        for beta in (0.02, 0.04):
            x, y = [light(p, Law(n), [8 * p.R, 0], [-beta * C, 0]).force[0] for n in ("tensor", "first_order")]
            err.append(abs(y / x - 1))
        self.assertAlmostEqual(err[1] / err[0], 4, delta=0.4)

    def test_thermal_balance(self):
        p = Params(**FAR)
        r = 40 * p.R
        absorbed = light(p, Law("point"), [r, 0], [0, 0]).absorbed
        flux = p.L / (4 * np.pi * r * r)
        self.assertAlmostEqual(absorbed / (p.absorption * flux * p.area), 1, 12)
        want = (p.absorption * flux / (2 * p.emissivity * 5.670374419e-8)) ** 0.25
        self.assertAlmostEqual(temperature(p, absorbed), want, 9)

    def test_limb_law_reduces_to_uniform_disk(self):
        p = Params()
        a = light(p, Law("limb", limb_u=0.0), [5.5 * p.R, p.R], [-0.04 * C, 0]).force
        b = light(p, Law("quad"), [5.5 * p.R, p.R], [-0.04 * C, 0]).force
        np.testing.assert_allclose(a, b, rtol=0, atol=1e-12 * np.linalg.norm(b))   # z is zero

    def test_impossible_inputs_rejected(self):
        for bad in (dict(speed_pct=100), dict(absorption=1.2), dict(area=-1), dict(L_sun=float("nan"))):
            with self.assertRaises(ValueError):
                Params(**bad)
        p = Params()
        for pos, v in (([0.5 * p.R, 0], [0, 0]), ([5 * p.R, 0], [1.01 * C, 0])):
            with self.assertRaises(ValueError):
                light(p, Law(), pos, v)


if __name__ == "__main__":
    unittest.main()
