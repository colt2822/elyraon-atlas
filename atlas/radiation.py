import math


def radiation(d, br, bt, theta, flux, sigma, alpha):
    """Uniform bright disk, rest-frame mirror plus isotropic re-emission. SI."""
    if (
        not all(map(math.isfinite, (d, br, bt, theta, flux, sigma, alpha)))
        or flux < 0
        or d < 2
        or sigma <= 0
        or not 0 <= alpha <= 1
    ):
        raise ValueError("Invalid input")

    mu0 = math.sqrt(1 - 1 / d**2)
    delta = 1 / d**2 / (1 + mu0)
    I0 = 2 * flux * delta
    I1 = flux / d**2
    I2 = I0 * (1 + mu0 + mu0**2) / 3

    beta = math.sqrt(br**2 + bt**2)
    if beta >= 1:
        raise ValueError("beta >= 1")
    g = 1 / math.sqrt(1 - beta**2)

    n_rest = (math.cos(theta), math.sin(theta))

    # Contract cT with the Lorentz-transformed surface normal. The z
    # component integrates out by reflection symmetry about the orbit plane.
    sp = g * g / (g + 1)
    B0 = (g, -g * br, -g * bt)
    Br = (-g * br, 1 + sp * br * br, sp * br * bt)
    Bt = (-g * bt, sp * bt * br, 1 + sp * bt * bt)
    N0, Nr, Nt = [n_rest[0] * a + n_rest[1] * b for a, b in zip(Br, Bt)]
    if Nr <= 0 or N0 + Nr * mu0 - abs(Nt) / d <= 0:
        raise ValueError("Partial disk illumination outside model")
    tn = (I0 * N0 + I1 * Nr, I1 * N0 + I2 * Nr, (I0 - I2) * Nt / 2)

    def project(row):
        return row[0] * tn[0] + row[1] * tn[1] + row[2] * tn[2]

    incident_flux = project(B0)
    traction = (project(Br), project(Bt))
    n_dot_T = n_rest[0] * traction[0] + n_rest[1] * traction[1]

    A_rest = (
        2 * (1 - alpha) * n_dot_T * n_rest[0] + alpha * traction[0],
        2 * (1 - alpha) * n_dot_T * n_rest[1] + alpha * traction[1],
    )
    A_rest = (A_rest[0] / (299792458 * sigma), A_rest[1] / (299792458 * sigma))

    beta_dot_A = br * A_rest[0] + bt * A_rest[1]
    factor = g / (g + 1) * beta_dot_A

    A_lab = ((A_rest[0] - br * factor) / g**2, (A_rest[1] - bt * factor) / g**2)

    absorbed = alpha * incident_flux

    return (A_lab[0], A_lab[1], absorbed)
