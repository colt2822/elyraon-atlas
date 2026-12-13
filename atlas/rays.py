"""Independent light-ray quadrature for the uniform stellar disk."""

from math import sqrt, cos, sin
from .interstellar import C


def rays(d, br, bt, theta, flux, sigma, alpha):
    # Two Gauss nodes in cos(angle), four azimuths. After the boost the
    # integrands remain quadratic in photon direction for full illumination.
    width = (1 / d**2) / (1 + sqrt(1 - 1 / d**2))
    g = 1 / sqrt(1 - br * br - bt * bt)
    nr, nt = cos(theta), sin(theta)
    xr = xt = q = 0.0
    for node in [-1 / sqrt(3), 1 / sqrt(3)]:
        r = 1 - width * (1 + node) / 2
        u = sqrt(1 - r * r)
        for t in (u, 0.0, -u, 0.0):
            dot = br * r + bt * t
            freq = g * (1 - dot)
            boost = g * (g * dot / (g + 1) - 1)
            x, y = r + boost * br, t + boost * bt
            h = nr * x + nt * y
            if h <= 0:
                raise ValueError("Backlit ray")
            q += alpha * freq * h
            xr += h * (alpha * x + 2 * (1 - alpha) * nr * h)
            xt += h * (alpha * y + 2 * (1 - alpha) * nt * h)
    w = flux * width / 4
    # Boost rest four-force back then differentiate p=gamma*m*v.
    time = g * (br * xr + bt * xt)
    boost = g * time / (1 + g)
    scale = w / (g * g * C * sigma)
    return (xr + br * (boost - time)) * scale, (xt + bt * (boost - time)) * scale, q * w
