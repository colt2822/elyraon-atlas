"""Minimal SI dimensional analysis: dimensions are exponents of (m, kg, s, K).

Used to check constants and equation templates, never inside integrator loops.
"""
from dataclasses import dataclass


class DimensionError(TypeError):
    pass


def _d(m=0, kg=0, s=0, K=0):
    return (m, kg, s, K)


UNITS = {
    "1": _d(), "m": _d(m=1), "kg": _d(kg=1), "s": _d(s=1), "K": _d(K=1),
    "m/s": _d(m=1, s=-1), "m/s2": _d(m=1, s=-2), "m2": _d(m=2), "kg/m2": _d(m=-2, kg=1),
    "N": _d(m=1, kg=1, s=-2), "J": _d(m=2, kg=1, s=-2), "W": _d(m=2, kg=1, s=-3),
    "W/m2": _d(kg=1, s=-3), "J/kg": _d(m=2, s=-2), "m3/s2": _d(m=3, s=-2),
    "W/m2/K4": _d(kg=1, s=-3, K=-4),
}


@dataclass(frozen=True)
class Q:
    value: float
    dim: tuple = UNITS["1"]

    @classmethod
    def of(cls, value, unit):
        return cls(float(value), UNITS[unit])

    @staticmethod
    def _q(x):
        return x if isinstance(x, Q) else Q(float(x))

    def _same(self, other):
        other = Q._q(other)
        if other.dim != self.dim:
            raise DimensionError(f"incompatible dimensions {self.dim} and {other.dim}")
        return other

    def __add__(self, o):
        return Q(self.value + self._same(o).value, self.dim)

    __radd__ = __add__

    def __sub__(self, o):
        return Q(self.value - self._same(o).value, self.dim)

    def __rsub__(self, o):
        return Q._q(o) - self

    def __neg__(self):
        return Q(-self.value, self.dim)

    def __mul__(self, o):
        o = Q._q(o)
        return Q(self.value * o.value, tuple(a + b for a, b in zip(self.dim, o.dim)))

    __rmul__ = __mul__

    def __truediv__(self, o):
        o = Q._q(o)
        return Q(self.value / o.value, tuple(a - b for a, b in zip(self.dim, o.dim)))

    def __rtruediv__(self, o):
        return Q._q(o) / self

    def __pow__(self, p):
        dim = tuple(a * p for a in self.dim)
        if any(x != int(x) for x in dim):
            raise DimensionError(f"non-integer dimension {dim}")
        return Q(self.value ** p, tuple(int(x) for x in dim))

    def expect(self, unit):
        if self.dim != UNITS[unit]:
            raise DimensionError(f"expected {unit} {UNITS[unit]}, got {self.dim}")
        return self.value


def audit_equations():
    """Evaluate each equation of the model with dimensioned quantities. Raises on mismatch."""
    from math import pi

    from . import constants as k
    L, R, mu = k.L_SUN.q * 1.56, k.R_SUN.q * 1.224, k.GM_SUN.q * 1.10
    A, sigma_s, payload = Q.of(1e5, "m2"), Q.of(0.85e-6, "kg/m2"), Q.of(1e-3, "kg")
    m = A * sigma_s + payload
    B = L / (4 * pi ** 2 * R ** 2)                       # radiance (per steradian, dimensionless)
    r = 5.01 * R
    F = (2 - 1e-4) * A * 2 * pi * B * (1 - (1 - (R / r) ** 2) ** 0.5 * (1 - (R / r) ** 2)) / (3 * k.C.q)
    a = F / m
    g = mu / r ** 2
    T = (1e-4 * A * pi * B * (R / r) ** 2 / (2 * 0.8 * k.SIGMA_SB.q * A)) ** 0.25
    v = 1.2 * (mu / r) ** 0.5
    energy = v ** 2 / 2 - mu / r
    period = 2 * pi * ((mu / (-2 * energy)) ** 3 / mu) ** 0.5
    return {
        "sail_mass_kg": m.expect("kg"), "radiance_W_m2": B.expect("W/m2"), "force_N": F.expect("N"),
        "light_accel_m_s2": a.expect("m/s2"), "gravity_m_s2": g.expect("m/s2"),
        "temperature_K": T.expect("K"), "speed_m_s": v.expect("m/s"),
        "energy_J_kg": energy.expect("J/kg"), "period_s": period.expect("s"),
        "lightness_number": (a / g).expect("1"),
    }
