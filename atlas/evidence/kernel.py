"""Light force on a flat sail, derived independently of atlas/radiation.py and atlas/rays.py.

Three relativistic paths:
  quad     rest-frame disk quadrature (same algorithm as the pre-registered model)
  tensor   Lorentz boost of the disk's radiation stress-energy tensor, closed form; shares no
           aberration or quadrature code with the others
  balance  star-frame bookkeeping: momentum in, momentum out, length-contracted area. Reuses the
           ray set and aberration of quad; tests the D^2 intensity rule and the force transform
Deliberately approximate laws, for ablation: static, first_order, point, limb.
"""
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np

from . import constants as k

C = k.C.value
RELATIVISTIC = ("quad", "tensor", "balance")
LAWS = RELATIVISTIC + ("static", "first_order", "point", "limb")


@dataclass(frozen=True)
class Params:
    """One encounter. Speed and offset use the brief's conventions at start_R."""
    speed_pct: float = 4.493810435422738
    offset: float = 0.994629022507108      # units of R_ref
    pitch_deg: float = 40.0
    exponent: float = 10.0
    steer_R: float = 5.01                  # steering law corner, units of stellar radius
    area: float = 100000.0                 # m2
    density_mg_m2: float = 0.85
    payload_g: float = 1.0
    absorption: float = 100e-6
    emissivity: float = 0.8
    limit_K: float = 450.0
    L_sun: float = 1.56
    R_sun: float = 1.224
    M_sun: float = 1.10
    R_ref_sun: float = 1.224               # length unit of the initial state
    start_R: float = 500.0
    light_scale: float = 1.0               # multiplier on radiance: error in light force per mass

    def __post_init__(self):
        values = [getattr(self, f) for f in self.__dataclass_fields__]
        if not np.all(np.isfinite(values)):
            raise ValueError("non-finite parameter")
        if not 0 <= self.speed_pct < 100:
            raise ValueError("speed must be below c")
        if not 0 <= self.absorption <= 1 or not 0 < self.emissivity <= 1:
            raise ValueError("optical coefficient outside [0, 1]")
        if min(self.area, self.density_mg_m2, self.L_sun, self.R_sun, self.M_sun,
               self.light_scale) <= 0 or self.payload_g < 0:
            raise ValueError("non-physical sail or star")

    @classmethod
    def from_atlas(cls, p, **over):
        """Accept the parameter dict used in ATLAS reports."""
        if p.get("star", "A") != "A" or p.get("drive", "sail") != "sail":
            raise ValueError("only the alpha Cen A sail case is modelled")
        base = dict(speed_pct=p["speed"], offset=p["offset"], pitch_deg=p["pitch"],
                    exponent=p["exponent"], area=p["area"], density_mg_m2=p["density"],
                    payload_g=p["payload"], absorption=p["absorption"] * 1e-6,
                    emissivity=p["emissivity"], limit_K=p["limit"])
        return cls(**{**base, **over})

    def star(self, name):
        s = k.STARS[name]
        return replace(self, L_sun=s["L"].value, R_sun=s["R"].value, M_sun=s["M"].value)

    @property
    def mass(self):
        return self.area * self.density_mg_m2 * 1e-6 + self.payload_g * 1e-3

    @property
    def R(self):
        return self.R_sun * k.R_SUN.value

    @property
    def mu(self):
        return self.M_sun * k.GM_SUN.value

    @property
    def L(self):
        return self.L_sun * k.L_SUN.value * self.light_scale

    @property
    def B(self):
        return self.L / (4 * np.pi ** 2 * self.R ** 2)


@dataclass(frozen=True)
class Law:
    kind: str = "tensor"
    nmu: int = 8
    nphi: int = 16
    limb_u: float = 0.6

    def __post_init__(self):
        if self.kind not in LAWS:
            raise ValueError(f"unknown force law {self.kind}")


@dataclass(frozen=True)
class Light:
    force: np.ndarray       # star frame: d(gamma m v)/dt, N
    accel: np.ndarray       # coordinate acceleration, m/s2
    absorbed: float         # W, sail rest frame
    min_cos: float          # smallest n'.N' over the disk; <= 0 means both faces lit
    power: float            # dE/dt of the sail in the star frame, W


def pitch_angle(p, r):
    return np.radians(p.pitch_deg) * min(1.0, p.steer_R * p.R / r) ** p.exponent


def normal(p, x, y):
    r = np.hypot(x, y)
    a = pitch_angle(p, r)
    er = np.array([x, y, 0.0]) / r
    et = np.array([-y, x, 0.0]) / r
    return r, er, np.cos(a) * er + np.sin(a) * et


@lru_cache(maxsize=32)
def _nodes(nmu, nphi):
    x, w = np.polynomial.legendre.leggauss(nmu)
    ph = 2 * np.pi * (np.arange(nphi) + 0.5) / nphi
    return x, w, np.cos(ph), np.sin(ph), 2 * np.pi / nphi


def _rays(p, law, r, er):
    """Star-frame photon directions n and the flux weight I dOmega (W/m2) of each."""
    if law.kind == "point":
        return er[None, :], np.array([p.L / (4 * np.pi * r * r)])
    x, w, cph, sph, dphi = _nodes(law.nmu if law.kind != "limb" else 3 * law.nmu, law.nphi)
    et = np.array([-er[1], er[0], 0.0])
    ez = np.array([0.0, 0.0, 1.0])
    q = (p.R / r) ** 2
    if law.kind == "limb":      # variable: emission cosine s on the stellar surface
        s = (x + 1) / 2
        cos_t = np.sqrt(1 - q * (1 - s ** 2))
        weight = p.B / (1 - law.limb_u / 3) * (1 - law.limb_u * (1 - s)) * q * s / cos_t * w / 2
    else:
        one_m = q / (1 + np.sqrt(1 - q))
        cos_t = 1 - one_m * (1 - x) / 2
        weight = p.B * w * one_m / 2
    sin_t = np.sqrt((1 - cos_t) * (1 + cos_t))
    n = (cos_t[:, None, None] * er
         + sin_t[:, None, None] * (cph[None, :, None] * et + sph[None, :, None] * ez))
    return n.reshape(-1, 3), np.repeat(weight * dphi, cph.size)


def _boost(n, b, g):
    """Rotation-free boost of unit photon directions into the frame moving at b."""
    b2 = b @ b
    nb = n @ b
    D = g * (1 - nb)
    coeff = (g - 1) / b2 if b2 > 0 else 0.0
    return (n + np.outer(coeff * nb - g, b)) / D[:, None], D


def _accel_from_force(p, F, vel, g):
    b = vel / C
    return (F - (F @ b) * b) / (g * p.mass)


def light(p, law, pos, vel):
    pos = np.asarray(pos, float)
    v3 = np.array([vel[0], vel[1], 0.0])
    r, er, N = normal(p, pos[0], pos[1])
    if r <= p.R:
        raise ValueError("inside the star")
    b = v3 / C
    b2 = b @ b
    if b2 >= 1:
        raise ValueError("speed at or above c")
    g = 1 / np.sqrt(1 - b2)
    alpha, rho = p.absorption, 1 - p.absorption

    if law.kind == "tensor":
        cs = np.sqrt(1 - (p.R / r) ** 2)
        om = (p.R / r) ** 2 / (1 + cs)
        flux = 2 * np.pi * p.B
        E, Q = flux * om, flux * om * (1 + cs) / 2
        Prr = flux * om * (1 + cs + cs * cs) / 3
        T = np.empty((4, 4))
        T[0, 0] = E
        T[0, 1:] = T[1:, 0] = Q * er
        T[1:, 1:] = (E - Prr) / 2 * np.eye(3) + (1.5 * Prr - E / 2) * np.outer(er, er)
        Lb = np.eye(4)
        Lb[0, 0] = g
        Lb[0, 1:] = Lb[1:, 0] = -g * b
        if b2 > 0:
            Lb[1:, 1:] += (g - 1) * np.outer(b, b) / b2
        Tp = Lb @ T @ Lb.T
        tN = Tp[1:, 1:] @ N
        F_rest = p.area / C * (alpha * tN + 2 * rho * (N @ tN) * N)
        absorbed = alpha * p.area * (Tp[0, 1:] @ N)
        # closed form is valid only while every disk ray lights the same face
        min_cos = _edge_cos(p, r, er, b, g, N)
        if min_cos <= 0:
            raise ValueError("partial disk illumination: use the quad law")
        return _from_rest_force(p, F_rest, absorbed, min_cos, v3, g)

    n, wI = _rays(p, law, r, er)

    if law.kind == "static":
        c = n @ N
        inc = wI * np.abs(c)
        F = p.area / C * (alpha * (inc @ n) + 2 * rho * np.sum(inc * c) * N)
        return Light(F, F / p.mass, alpha * p.area * inc.sum(), float(c.min()), float(F @ v3))

    if law.kind == "first_order":
        nb = n @ b
        D = 1 - nb
        n1 = n - b + nb[:, None] * n
        c = n1 @ N
        inc = wI * D * D * np.abs(c)
        F = p.area / C * (alpha * (inc @ n1) + 2 * rho * np.sum(inc * c) * N)
        return Light(F, F / p.mass, alpha * p.area * inc.sum(), float(c.min()), float(F @ v3))

    if law.kind == "balance":
        # Area vector of the moving, length-contracted sail at one instant of star time.
        S = p.area * N / g
        if b2 > 0:
            S = S + p.area * (1 - 1 / g) * (N @ b) / b2 * b
        P_in = wI * np.abs((n - b) @ S)                     # W arriving per unit star time
        np_, D = _boost(n, b, g)
        refl = np_ - 2 * (np_ @ N)[:, None] * N
        back, _ = _boost(refl, -b, g)                       # outgoing direction, star frame
        D_back = g * (1 + refl @ b)
        out_momentum = rho * (D * D_back)[:, None] * back
        emitted = alpha * (g * D)[:, None] * b              # isotropic in rest frame
        F = (P_in[:, None] * (n - out_momentum - emitted)).sum(axis=0) / C
        power = float(np.sum(P_in * (1 - rho * D * D_back - alpha * g * D)))
        absorbed = float(alpha * g * np.sum(P_in * D))
        return Light(F, _accel_from_force(p, F, v3, g), absorbed, float((np_ @ N).min()), power)

    # quad, point, limb: momentum balance in the instantaneous rest frame
    np_, D = _boost(n, b, g)
    c = np_ @ N
    inc = wI * D * D * np.abs(c)
    F_rest = p.area / C * (alpha * (inc @ np_) + 2 * rho * np.sum(inc * c) * N)
    return _from_rest_force(p, F_rest, alpha * p.area * inc.sum(), float(c.min()), v3, g)


def _from_rest_force(p, F_rest, absorbed, min_cos, v3, g):
    """A pure force (no rest-frame heating) carried to the star frame."""
    v2 = v3 @ v3
    if v2 == 0:
        F = F_rest
    else:
        par = (F_rest @ v3) / v2 * v3
        F = par + (F_rest - par) / g
    return Light(F, _accel_from_force(p, F, v3, g), absorbed, min_cos, float(F @ v3))


def _edge_cos(p, r, er, b, g, N):
    """n'.N' minimised over the rim of the stellar disk (64 points)."""
    cs = np.sqrt(1 - (p.R / r) ** 2)
    et = np.array([-er[1], er[0], 0.0])
    ph = np.linspace(0, 2 * np.pi, 64, endpoint=False)
    n = cs * er + p.R / r * (np.cos(ph)[:, None] * et + np.sin(ph)[:, None] * np.array([0, 0, 1.0]))
    return float((_boost(n, b, g)[0] @ N).min())


def temperature(p, absorbed):
    return (absorbed / (2 * p.emissivity * k.SIGMA_SB.value * p.area)) ** 0.25
