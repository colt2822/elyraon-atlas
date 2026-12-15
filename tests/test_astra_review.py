import math
import unittest

import numpy as np
from scipy.integrate import solve_ivp

from atlas import validation as v
from atlas.evidence.astra003 import system, guidance


def _tuned_params(radius=5.01):
    """ATLAS parameter dict equivalent to the retuned astra003 Params object."""
    prm = system.tuned(radius)
    p = dict(v.ORIGINAL)
    p.update(
        speed=prm.speed_pct,
        offset=prm.offset,
        pitch=prm.pitch_deg,
        exponent=prm.exponent,
        area=prm.area,
        density=prm.density_mg_m2,
        payload=prm.payload_g,
        absorption=prm.absorption * 1e6,
        emissivity=prm.emissivity,
        limit=prm.limit_K,
    )
    return p, prm


class DenseExtremaAudit(unittest.TestCase):
    def test_dense_peak_matches_independent_sampling_near_kink(self):
        p, _prm = _tuned_params()
        f, _mu = v.setup(p)
        sol = v.polar(p)
        t0, t1 = 0.0, float(sol.t[-1])
        ext = v._path_extremes(p, f, sol, t0, t1, samples=161)

        ts = np.linspace(t0, t1, 16000)
        temps = np.array(
            [v._temperature_at(p, f, sol, t) for t in ts], dtype=float
        )
        self.assertTrue(np.isfinite(temps).any())
        ref_peak = float(np.nanmax(temps))
        tol = 1e-6 * max(1.0, abs(ref_peak))

        self.assertTrue(math.isfinite(ext["maxTemp"]))
        # The refined continuous extreme cannot be below the dense sample, and
        # must agree with it to within a tiny numerical tolerance.
        self.assertGreaterEqual(ext["maxTemp"] + tol, ref_peak)
        self.assertLessEqual(ext["maxTemp"], ref_peak + tol)

    def test_kink(self):
        p = v.polar(v.ORIGINAL, 5.01)
        f, _mu = v.setup(p)
        sol = v.polar(p)
        t1 = float(sol.t[-1])
        k = v._kink_times(p, sol, 0.0, t1)
        self.assertTrue(k)
        last = k[-1]
        kt = float(last)
        kr = float(sol.sol(kt)[0])
        ktemp = v._temperature_at(p, f, sol, kt)
        self.assertAlmostEqual(kt, t1, delta=1e-5)
        self.assertAlmostEqual(kr, 5.01000000000243, delta=1e-5)
        self.assertAlmostEqual(ktemp, 216.7207456, delta=1e-5)

        ext41 = v._path_extremes(p, f, sol, 0.0, t1, samples=41)
        ext161 = v._path_extremes(p, f, sol, 0.0, t1, samples=161)
        self.assertAlmostEqual(ext41["maxTemp"], ext161["maxTemp"], delta=1e-5)
        self.assertAlmostEqual(ext161["maxTemp"], 221.74257073, delta=1e-5)

    def test_delay_min_heat_clearance_and_positive_delay(self):
        p, _prm = _tuned_params()
        f, mu = v.setup(p)
        sol = v.polar(p)
        state = sol.y[:, -1]
        seconds = 0.1
        res = v.delay_test(p, seconds, state)
        self.assertEqual(res["seconds"], seconds)
        self.assertGreater(res["seconds"], 0.0)
        self.assertTrue(math.isfinite(res["minHeat"]))
        self.assertLessEqual(res["minHeat"], res["peak"] + 1e-9)
        self.assertLessEqual(res["minHeat"], res["coolest"] + 1e-9)

        # Independent dense replay of the same delay leg using only v.light
        # and v.radiation, not delay_test internals.
        span = seconds * v.V / f.r

        def rhs(t, z):
            d, u, l = z
            ar, at, _, _ = v.light(p, f, d, u, l / d, v.radiation)
            return u, l * l / d**3 - mu / d**2 + ar, d * at

        s = solve_ivp(
            rhs,
            (0.0, span),
            [float(x) for x in state],
            rtol=1e-11,
            atol=1e-13,
            method="DOP853",
            dense_output=True,
        )
        self.assertTrue(s.success)
        ts = np.linspace(0.0, span, 4000)
        temps = np.array([v._temperature_at(p, f, s, t) for t in ts], dtype=float)
        radii = np.array([float(s.sol(t)[0]) for t in ts])
        self.assertTrue(np.isfinite(temps).any())
        ref_min = float(np.nanmin(temps))
        tol = 1e-5 * max(1.0, abs(ref_min))
        self.assertAlmostEqual(res["minHeat"], ref_min, delta=tol)

        # Independent clearance: the reported closest approach cannot exceed
        # the smallest radius traced on the positive-delay leg.
        self.assertLessEqual(res["closest"], float(np.nanmin(radii)) + 1e-9)
        self.assertLessEqual(res["closest"], float(state[0]) + 1e-9)


class CanonicalReferenceLawAudit(unittest.TestCase):
    def test_frozen_reference_and_namespaces(self):
        frozen = system.FROZEN
        self.assertAlmostEqual(frozen.offset, 1.0129121632256204, places=12)
        self.assertEqual(int(frozen.exponent), 10)
        self.assertAlmostEqual(frozen.speed_pct, 4.365173083222335, places=12)
        self.assertAlmostEqual(frozen.pitch_deg, 40.0, places=12)
        self.assertAlmostEqual(frozen.steer_R, 5.01, places=12)

        prm = system.tuned(5.01)
        self.assertNotAlmostEqual(prm.offset, frozen.offset)
        self.assertTrue(math.isfinite(prm.offset))
        # The retuned object must be usable as the ATLAS reference dict.
        p, _ = _tuned_params(5.01)
        f, _mu = v.setup(p)
        self.assertTrue(math.isfinite(f.r))
        self.assertAlmostEqual(p["speed"], prm.speed_pct, places=12)
        self.assertAlmostEqual(p["offset"], prm.offset, places=12)

        self.assertTrue(callable(v.replay))
        self.assertTrue(callable(system.tuned))
        lo, hi = guidance.wilson(5, 10)
        self.assertGreaterEqual(lo, 0.0)
        self.assertLessEqual(hi, 1.0)
        self.assertLess(lo, 0.5)
        self.assertGreater(hi, 0.5)


if __name__ == "__main__":
    unittest.main()
