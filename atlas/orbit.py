import numpy as np
from scipy.integrate import solve_ivp
import math


def simulate(p):
    mu = 4 * math.pi**2 * p["mass"]
    r0 = p["radius"]
    vc = math.sqrt(mu / r0)
    v0 = vc * p["speed"]
    th = math.radians(p["tilt"])
    # position along x, velocity tangential in tilted plane
    state0 = [r0, 0.0, 0.0, 0.0, v0 * math.cos(th), v0 * math.sin(th)]
    E0 = 0.5 * (state0[3] ** 2 + state0[4] ** 2 + state0[5] ** 2) - mu / r0
    Lx = state0[1] * state0[5] - state0[2] * state0[4]
    Ly = state0[2] * state0[3] - state0[0] * state0[5]
    Lz = state0[0] * state0[4] - state0[1] * state0[3]
    L0 = math.sqrt(Lx * Lx + Ly * Ly + Lz * Lz)
    a = -mu / (2 * E0)
    e = math.sqrt(max(0.0, 1 + 2 * E0 * L0 * L0 / (mu * mu)))
    peri = a * (1 - e)
    apo = a * (1 + e)

    def rhs(t, y):
        r = y[:3]
        v = y[3:]
        rn = math.sqrt(r[0] ** 2 + r[1] ** 2 + r[2] ** 2)
        acc = -mu * r / rn**3
        return [v[0], v[1], v[2], acc[0], acc[1], acc[2]]

    T = p["years"]
    te = np.linspace(0.0, T, 721)
    sol = solve_ivp(
        rhs,
        (0.0, T),
        state0,
        method="DOP853",
        t_eval=te,
        rtol=1e-12,
        atol=1e-14,
        dense_output=False,
    )
    if not sol.success:
        raise ArithmeticError(sol.message)
    rows = []
    e_drift = 0.0
    m_drift = 0.0
    for i in range(len(sol.t)):
        t = sol.t[i]
        y = sol.y[:, i]
        r = y[:3]
        v = y[3:]
        rn = math.sqrt(r[0] ** 2 + r[1] ** 2 + r[2] ** 2)
        acc = mu / (rn * rn)
        E = 0.5 * (v[0] ** 2 + v[1] ** 2 + v[2] ** 2) - mu / rn
        Lv = [
            r[1] * v[2] - r[2] * v[1],
            r[2] * v[0] - r[0] * v[2],
            r[0] * v[1] - r[1] * v[0],
        ]
        Lm = math.sqrt(Lv[0] ** 2 + Lv[1] ** 2 + Lv[2] ** 2)
        e_drift = max(e_drift, abs((E - E0) / E0) if E0 != 0 else abs(E))
        m_drift = max(m_drift, abs((Lm - L0) / L0) if L0 != 0 else abs(Lm))
        rows.append(
            [
                float(t),
                float(r[0]),
                float(r[1]),
                float(r[2]),
                float(v[0]),
                float(v[1]),
                float(v[2]),
                float(acc),
                float(E),
                float(Lm),
            ]
        )
    return {
        "samples": rows,
        "energyDrift": float(e_drift),
        "momentumDrift": float(m_drift),
        "peri": float(peri),
        "apo": float(apo),
    }
