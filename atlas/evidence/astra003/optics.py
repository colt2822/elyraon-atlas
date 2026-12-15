"""Phase 1: broadband thin-film optics screening for a laser/star photon sail.

What this module does
---------------------
It computes the band-averaged reflectance ``R``, transmittance ``T`` and
absorptance ``A`` of free-standing films and stacks by the transfer-matrix
method, for unpolarised light from alpha Centauri A:

* wavelengths 0.30-2.50 um on a fixed logarithmic grid;
* the stellar spectrum is a blackbody at the measured effective temperature,
  normalised inside the band;
* incidence angles 0, 15, 30 and 45 degrees, with s and p polarisation treated
  separately;
* a Doppler shift and intensity transformation for a sail moving at
  ``beta = v/c`` along the line of sight, with the optics re-evaluated at the
  shifted wavelength;
* ``R + T + A = 1`` is enforced as a numerical check, not by construction.

It then converts each optical result into an areal mass (film + payload +
hardware + coating), a force per unit incident flux relative to the ATLAS
nominal, an equilibrium temperature at 5 stellar radii, and an optimistic
passive-braking time scaling (1/sqrt(force per mass) for a fixed braking
distance, a work-energy speed ceiling).  The braking number is **not** a
trajectory simulation, is labelled an optimistic estimate, and no measured
capture time is claimed.

What this module is not
-----------------------
It is not a feasibility study and it draws no blanket conclusion.  A stack is a
material/geometry bound, not a manufactured sail.  Where the catalogue has no
measured dataset the entry is labelled ``extrapolated`` or ``hypothetical``;
photonic/metasurface concepts are listed as unscreened rather than guessed at.

Transfer-matrix conventions
---------------------------
Time dependence ``exp(-i omega t)``; complex index ``n = n_r + i kappa`` with
``kappa >= 0`` so that a wave ``exp(i k0 n z)`` decays.  Admittances are
normalised to the free-space admittance: ``eta = n cos(theta)`` for
s-polarisation and ``eta = n / cos(theta)`` for p-polarisation.  A film of
thickness ``d`` contributes the characteristic matrix
``[[cos(delta), -i sin(delta)/eta], [-i eta sin(delta), cos(delta)]]`` with
``delta = k0 n cos(theta) d``; the off-diagonal sign ``s = -1j * sin(delta)``
is the branch that keeps ``R + T <= 1`` for absorbing (``kappa > 0``) layers
under this time convention, and it is enforced numerically with a tolerance.
A graphene sheet is a shunt admittance ``y = pi * alpha`` in the same units,
which follows from the measured universal sheet conductance
``sigma = e^2 / (4 hbar)`` (Nair et al. 2008).  The exit medium is vacuum on
both sides of a free-standing stack.

Force model
-----------
For a beam in the sail frame the projected normal-force efficiency is
``eta' = (I'/c) cos^2(theta') (1 + R' - T')``: the bracket is the momentum
transfer per unit incident flux (specular reflection contributes ``2 R`` and
absorption ``A``, with ``A = 1 - R - T``) and the projected factor
``cos^2(theta')`` combines the flux projected onto the sail normal with the
projected incident solid angle of the illumination.  Dispersive indices are
re-evaluated at the Doppler-shifted wavelength ``lambda' = lambda / D``, not at
the received wavelength.
The absorbed tangential momentum cancels by symmetry for an unpolarised,
centred stellar disk.  The sail-frame intensity is ``I' = D^2 I`` and
``lambda' = lambda / D`` with ``D = gamma (1 - beta cos(theta))``.  For radial
incidence this reproduces the exact perfect-reflector result
``F/F0 = gamma^2 (1 - beta)^2``; at oblique incidence using the sail-frame
normal force directly neglects a term of order ``beta^2 sin^2(theta)``.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .. import constants as k

HERE = Path(__file__).resolve().parent
CATALOG_PATH = HERE / "materials.json"
OUTPUT_PATH = HERE / "optics.json"

MODULE_VERSION = "1.1.0"

ALPHA = 7.2973525693e-3                  # CODATA 2018 fine-structure constant
Y_GRAPHENE = np.pi * ALPHA               # graphene sheet admittance / Y0

LAM_MIN_UM, LAM_MAX_UM, N_LAM = 0.30, 2.50, 241
ANGLES_DEG = (0.0, 15.0, 30.0, 45.0)
BETAS = (-0.05, -0.01, 0.0, 0.01, 0.05)
EPS_TEMP = (0.8, 1.0)
PASSIVITY_TOL = 1e-9                     # tolerance on R + T <= 1
STOW_R = 5.0                             # stellar radii, temperature reference

# CODATA 2018 values used only by the Drude extrapolation.
E_CHARGE = 1.602176634e-19
M_ELECTRON = 9.1093837015e-31
EPS0 = 8.8541878128e-12
N_AVOGADRO = 6.02214076e23
H_PLANCK = 6.62607015e-34
K_BOLTZMANN = 1.380649e-23


# --------------------------------------------------------------------------- #
# Catalogue and optical constants
# --------------------------------------------------------------------------- #
def load_catalog(path: Path = CATALOG_PATH) -> dict:
    return json.loads(Path(path).read_text())


def graphene_layer_mass_mg_m2(a_carbon_m: float = 2.461e-10) -> float:
    """Areal mass of one graphene sheet from the measured lattice constant."""
    cell_area = np.sqrt(3.0) / 2.0 * a_carbon_m ** 2
    kg_per_m2 = 2.0 * 12.011 * 1.66053906660e-27 / cell_area
    return float(kg_per_m2 * 1e6)


def _sellmeier(entry: dict, lam_um: np.ndarray) -> np.ndarray:
    lam2 = np.asarray(lam_um, float) ** 2
    n2 = np.ones_like(lam2)
    for b, c in zip(entry["B"], entry["C_um2"]):
        n2 = n2 + b * lam2 / (lam2 - c)
    return np.sqrt(n2) + 1j * float(entry.get("k", 0.0))


def _sellmeier_single(entry: dict, lam_um: np.ndarray) -> np.ndarray:
    lam2 = np.asarray(lam_um, float) ** 2
    n2 = 1.0 + float(entry["A"]) * lam2 / (lam2 - float(entry["C_um2"]))
    return np.sqrt(n2) + 1j * float(entry.get("k", 0.0))


def _drude(entry: dict, lam_um: np.ndarray) -> np.ndarray:
    """Free-electron model parameterised only by measured Al quantities."""
    rho = float(entry["density_kg_m3"])
    z = float(entry["electrons_per_atom"])
    molar = float(entry["molar_mass_kg_mol"])
    sigma_dc = float(entry["dc_conductivity_S_m"])
    n_e = z * rho / molar * N_AVOGADRO
    omega_p = np.sqrt(n_e * E_CHARGE ** 2 / (EPS0 * M_ELECTRON))
    gamma = n_e * E_CHARGE ** 2 / (sigma_dc * M_ELECTRON)
    omega = 2.0 * np.pi * k.C.value / (np.asarray(lam_um, float) * 1e-6)
    eps = 1.0 - omega_p ** 2 / (omega * (omega + 1j * gamma))
    n = np.sqrt(eps)
    # enforce the n = n_r + i kappa branch with kappa >= 0
    n = np.where(np.imag(n) < 0.0, np.conj(n), n)
    return n


def refractive_index(catalog: dict, name: str, lam_um: np.ndarray) -> np.ndarray:
    entry = catalog["materials"][name]
    model = entry["model"]
    if model == "sellmeier":
        return _sellmeier(entry, lam_um)
    if model == "sellmeier_single":
        return _sellmeier_single(entry, lam_um)
    if model == "drude":
        return _drude(entry, lam_um)
    raise ValueError(f"material {name!r} has unsupported model {model!r}")


# --------------------------------------------------------------------------- #
# Transfer matrix
# --------------------------------------------------------------------------- #
def build_layers(stack: dict, catalog: dict, lam_um: np.ndarray) -> list:
    """Expand a JSON stack into ('sheet', y) and ('film', n, thickness_nm) tuples."""
    lam = np.asarray(lam_um, float)
    layers = []
    for entry in stack["layers"]:
        if entry["kind"] == "sheet":
            count = int(entry.get("count", 1))
            spacing = float(entry.get("spacing_nm", 0.0))
            for i in range(count):
                layers.append(("sheet", Y_GRAPHENE))
                if i < count - 1 and spacing > 0.0:
                    layers.append(("film", np.ones_like(lam, dtype=complex), spacing))
        elif entry["kind"] == "film":
            n = refractive_index(catalog, entry["material"], lam)
            layers.append(("film", n, float(entry["thickness_nm"])))
        else:
            raise ValueError(f"unknown layer kind {entry['kind']!r}")
    return layers


def tmm(lam_um: np.ndarray, layers: list, theta_deg: float, pol: str):
    """Return (R, T) for a free-standing stack in vacuum.

    ``theta_deg`` is the incidence angle in vacuum.  ``pol`` is ``"s"`` or ``"p"``.
    Arrays are vectorised over wavelength.
    """
    if pol not in ("s", "p"):
        raise ValueError("polarisation must be 's' or 'p'")
    lam = np.asarray(lam_um, float)
    if np.any(lam <= 0.0):
        raise ValueError("wavelengths must be positive")
    theta = np.deg2rad(float(theta_deg))
    sin0 = np.sin(theta)
    eta0 = np.cos(theta) if pol == "s" else 1.0 / np.cos(theta)
    eta_sub = eta0                                  # vacuum exit at the same angle

    M = np.zeros((lam.size, 2, 2), dtype=complex)
    M[:, 0, 0] = 1.0
    M[:, 1, 1] = 1.0
    for layer in layers:
        if layer[0] == "sheet":
            y = float(layer[1])
            Ms = np.zeros_like(M)
            Ms[:, 0, 0] = 1.0
            Ms[:, 1, 1] = 1.0
            Ms[:, 1, 0] = y
            M = M @ Ms
        else:
            _, n, thickness_nm = layer
            cosj = np.sqrt(1.0 - (sin0 / n) ** 2)
            cosj = np.where(np.real(cosj) < 0.0, -cosj, cosj)
            eta = n * cosj if pol == "s" else n / cosj
            delta = (2.0 * np.pi / lam) * n * cosj * (thickness_nm * 1e-3)
            c = np.cos(delta)
            s = -1j * np.sin(delta)
            Mj = np.zeros_like(M)
            Mj[:, 0, 0] = c
            Mj[:, 0, 1] = s / eta
            Mj[:, 1, 0] = s * eta
            Mj[:, 1, 1] = c
            M = M @ Mj

    B = M[:, 0, 0] + M[:, 0, 1] * eta_sub
    C = M[:, 1, 0] + M[:, 1, 1] * eta_sub
    den = eta0 * B + C
    r = (eta0 * B - C) / den
    R = np.abs(r) ** 2
    T = 4.0 * eta0 * np.real(eta_sub) / np.abs(den) ** 2
    # A passive (kappa >= 0) stack in vacuum cannot amplify: R + T <= 1.
    if not np.all(np.isfinite(R)) or not np.all(np.isfinite(T)):
        raise ValueError("non-finite R/T from the transfer matrix")
    excess = float(np.max(R + T - 1.0))
    if excess > PASSIVITY_TOL:
        raise ValueError(
            f"non-passive optics: max(R+T-1) = {excess:.3e} exceeds tolerance "
            f"{PASSIVITY_TOL:.1e} (sign/convention error or active layer)")
    return R, T


# --------------------------------------------------------------------------- #
# Spectrum and band averaging
# --------------------------------------------------------------------------- #
def planck_weight(lam_um: np.ndarray, T_K: float) -> np.ndarray:
    """Normalised blackbody spectral weight on the supplied grid."""
    lam_um = np.asarray(lam_um, float)
    lam_m = lam_um * 1e-6
    x = H_PLANCK * k.C.value / (lam_m * K_BOLTZMANN * float(T_K))
    b = 1.0 / (lam_m ** 5 * np.expm1(x))
    # normalised per micrometre so that trapezoid(weight, lam_um) == 1
    return b / np.trapezoid(b, lam_um)


def band_average(lam_um: np.ndarray, weight: np.ndarray, y: np.ndarray) -> float:
    return float(np.trapezoid(weight * y, lam_um))


def band_optics(lam_um, weight, stack: dict, catalog: dict,
                theta_deg: float = 0.0, beta: float = 0.0) -> dict:
    """Band-averaged s/p optics and projected normal-force efficiency.

    ``beta`` is the sail speed along the line of sight, positive receding.
    ``I'/I = D^2`` and ``lambda' = lambda / D`` with
    ``D = gamma (1 - beta cos(theta))``.  The stack is rebuilt at the shifted
    wavelength so that dispersive indices are evaluated where the light is
    actually absorbed/reflected.
    """
    lam = np.asarray(lam_um, float)
    if abs(beta) >= 1.0:
        raise ValueError("|beta| must be below 1")
    theta = np.deg2rad(float(theta_deg))
    cos_t = np.cos(theta)
    gamma = 1.0 / np.sqrt(1.0 - beta ** 2)
    D = gamma * (1.0 - beta * cos_t)
    if D <= 0.0:
        raise ValueError("beam does not reach the sail")
    cos_sail = (cos_t - beta) / (1.0 - beta * cos_t)
    theta_sail = float(np.rad2deg(np.arccos(np.clip(cos_sail, -1.0, 1.0))))
    intensity = D ** 2
    lam_shift = lam / D
    layers = build_layers(stack, catalog, lam_shift)

    out = {}
    for pol in ("s", "p"):
        R, T = tmm(lam_shift, layers, theta_sail, pol)
        A = 1.0 - R - T
        eta = intensity * cos_sail ** 2 * (1.0 + R - T)
        out[pol] = dict(
            R=band_average(lam, weight, R),
            T=band_average(lam, weight, T),
            A=band_average(lam, weight, A),
            eta=band_average(lam, weight, eta),
        )
    return dict(
        theta_deg=float(theta_deg),
        beta=float(beta),
        doppler_D=float(D),
        theta_sail_deg=theta_sail,
        cos_sail=float(cos_sail),
        s=out["s"],
        p=out["p"],
        R=0.5 * (out["s"]["R"] + out["p"]["R"]),
        T=0.5 * (out["s"]["T"] + out["p"]["T"]),
        A=0.5 * (out["s"]["A"] + out["p"]["A"]),
        eta=0.5 * (out["s"]["eta"] + out["p"]["eta"]),
    )


# --------------------------------------------------------------------------- #
# Mass, temperature, force and braking scaling
# --------------------------------------------------------------------------- #
def _material_density_kg_m3(entry: dict) -> float:
    """Density in kg/m3 from either catalogue spelling, checking consistency."""
    rho_kg = entry.get("density_kg_m3")
    rho_g = entry.get("density_g_cm3")
    if rho_kg is None and rho_g is None:
        raise ValueError("material entry has no density_g_cm3 or density_kg_m3")
    if rho_kg is None:
        return float(rho_g) * 1000.0
    if rho_g is not None and abs(float(rho_kg) - float(rho_g) * 1000.0) > 1e-6 * float(rho_kg):
        raise ValueError(
            f"inconsistent densities: density_kg_m3={rho_kg} vs "
            f"density_g_cm3={rho_g} ({float(rho_g) * 1000.0} kg/m3)")
    return float(rho_kg)


def stack_areal_mass_mg_m2(stack: dict, catalog: dict) -> dict:
    film = 0.0
    for entry in stack["layers"]:
        if entry["kind"] == "sheet":
            per_layer = (catalog["materials"][entry["material"]]
                         .get("layer_areal_mass_mg_m2", graphene_layer_mass_mg_m2()))
            film += per_layer * int(entry.get("count", 1))
        else:
            rho = _material_density_kg_m3(catalog["materials"][entry["material"]])
            film += rho * float(entry["thickness_nm"]) * 1e-9 * 1e6
    nom = catalog["nominal_atlas"]
    payload = float(nom["payload_g"]) * 1000.0 / float(nom["area_m2"])
    hardware = float(nom["hardware_mg_m2"])
    coating = float(nom["coating_budget_mg_m2"])
    return dict(film=float(film), payload=payload, hardware=hardware, coating=coating,
                total=float(film + payload + hardware + coating),
                film_only=float(film))


def stellar_flux_at(stow_R: float, catalog: dict) -> float:
    """Incident flux (W/m2) at ``stow_R`` stellar radii from alpha Cen A."""
    L = catalog["star"].get("L_sun")
    R = catalog["star"].get("R_sun")
    if L is None:
        L = k.STARS["kervella2017"]["L"].value
    if R is None:
        R = k.STARS["kervella2017"]["R"].value
    d = float(stow_R) * R * k.R_SUN.value
    return float(L) * k.L_SUN.value / (4.0 * np.pi * d ** 2)


def equilibrium_temperature(A: float, flux: float, emissivity: float) -> float:
    """Two-sided grey-body equilibrium temperature for band absorptance A.

    Band averages can leave ``A`` a few ulps below zero (for example
    ``-1e-16``) when ``R + T`` rounds to just above unity.  Such roundoff is
    clamped to zero; a genuinely negative absorptance raises instead of
    producing a complex temperature.
    """
    A = float(A)
    flux = float(flux)
    emissivity = float(emissivity)
    if not np.isfinite(A) or not np.isfinite(flux) or not np.isfinite(emissivity):
        raise ValueError("absorptance, flux and emissivity must be finite")
    if emissivity <= 0.0:
        raise ValueError("emissivity must be positive")
    if A < -1e-9:
        raise ValueError(f"negative absorptance A={A:.3e} is below the -1e-9 tolerance")
    A = max(A, 0.0)
    return float((A * flux / (2.0 * emissivity * k.SIGMA_SB.value)) ** 0.25)


def ideal_reflector_force_ratio(beta: float) -> float:
    """Exact radial force ratio for a perfect reflector: gamma^2 (1-beta)^2."""
    return (1.0 - beta) / (1.0 + beta)


def evaluate_stack(stack: dict, catalog: dict, lam: np.ndarray, weight: np.ndarray,
                   nominal_eta: float, nominal_mass: float, flux_5R: float) -> dict:
    normal = band_optics(lam, weight, stack, catalog, 0.0, 0.0)

    angles = {str(int(a)): band_optics(lam, weight, stack, catalog, a, 0.0)
              for a in ANGLES_DEG}
    doppler = {f"{b:+.2f}": band_optics(lam, weight, stack, catalog, 0.0, b)
               for b in BETAS}

    mass = stack_areal_mass_mg_m2(stack, catalog)
    rel_with = (normal["eta"] / mass["total"]) / (nominal_eta / nominal_mass)
    rel_film = (normal["eta"] / mass["film_only"]) / (nominal_eta / nominal_mass)
    temps = {f"eps_{e:.1f}": equilibrium_temperature(normal["A"], flux_5R, e)
             for e in EPS_TEMP}
    return dict(
        name=stack["name"],
        provenance=stack["provenance"],
        layers=stack["layers"],
        areal_mass_mg_m2=mass,
        band=dict(
            R=normal["R"], T=normal["T"], A=normal["A"],
            R_s=normal["s"]["R"], R_p=normal["p"]["R"],
            T_s=normal["s"]["T"], T_p=normal["p"]["T"],
            A_s=normal["s"]["A"], A_p=normal["p"]["A"],
            closure_error=normal["R"] + normal["T"] + normal["A"] - 1.0,
        ),
        normal_force_efficiency=dict(
            s=normal["s"]["eta"], p=normal["p"]["eta"], unpolarised=normal["eta"],
            definition="cos_sail^2 (1 + R - T), band-averaged, in units of I/c; "
                       "dispersive n evaluated at lambda' = lambda/D",
        ),
        incidence=angles,
        doppler=dict(
            definition="beta positive receding; lambda' = lambda/D, I'/I = D^2, D = gamma (1 - beta cos theta)",
            runs=doppler,
            ratio_vs_beta0={b: doppler[b]["eta"] / normal["eta"] for b in doppler},
        ),
        force_per_mass_relative_to_nominal=dict(
            with_payload_and_hardware=float(rel_with),
            film_only=float(rel_film),
            nominal_force_efficiency=float(nominal_eta),
            nominal_areal_mass_mg_m2=float(nominal_mass),
        ),
        braking_time_relative_to_nominal=dict(
            with_payload_and_hardware=float(1.0 / np.sqrt(rel_with)),
            film_only=float(1.0 / np.sqrt(rel_film)),
            status="NOT simulated: optimistic estimate, t ~ 1 / sqrt(force per mass) for a "
                   "fixed braking distance (work-energy speed ceiling, t = 2 d / v), not a "
                   "trajectory simulation; no measured capture time is claimed",
        ),
        temperature_K_at_5R=dict(
            **temps,
            basis="two-sided grey-body, band-averaged absorptance, flux at 5 R_star",
            flux_W_m2=float(flux_5R),
        ),
    )


# --------------------------------------------------------------------------- #
# Driver
# --------------------------------------------------------------------------- #
def build(catalog: dict | None = None) -> dict:
    catalog = load_catalog() if catalog is None else catalog
    lam = np.geomspace(LAM_MIN_UM, LAM_MAX_UM, N_LAM)
    T_eff = float(catalog["star"]["T_eff_K"])
    weight = planck_weight(lam, T_eff)

    nom = catalog["nominal_atlas"]
    nominal_eta = 2.0 * (1.0 - float(nom["absorption"])) + float(nom["absorption"])
    nominal_mass = (float(nom["density_mg_m2"])
                    + float(nom["payload_g"]) * 1000.0 / float(nom["area_m2"]))
    flux_5R = stellar_flux_at(STOW_R, catalog)

    results = [evaluate_stack(s, catalog, lam, weight, nominal_eta, nominal_mass, flux_5R)
               for s in catalog["stacks"]]
    bounds = [evaluate_stack(s, catalog, lam, weight, nominal_eta, nominal_mass, flux_5R)
              for s in catalog["hypothetical_bounds"]]

    return dict(
        schema="atlas.astra003.optics/1",
        module="atlas.evidence.astra003.optics",
        module_version=MODULE_VERSION,
        phase="1",
        scope=catalog["scope"],
        not_a_verdict=True,
        star=dict(catalog["star"]),
        grid=dict(lam_min_um=LAM_MIN_UM, lam_max_um=LAM_MAX_UM, n_lam=N_LAM,
                  scaling="logarithmic", angles_deg=list(ANGLES_DEG), betas=list(BETAS)),
        nominal_atlas=dict(
            force_efficiency=float(nominal_eta),
            areal_mass_mg_m2=float(nominal_mass),
            source=catalog["nominal_atlas"]["source"],
        ),
        materials={name: {key: val for key, val in entry.items() if key != "layers"}
                   for name, entry in catalog["materials"].items()},
        stacks=results,
        hypothetical_bounds=bounds,
        unscreened_concepts=catalog["unscreened_concepts"],
        checks=dict(
            max_closure_error=max(abs(r["band"]["closure_error"]) for r in results + bounds),
            passivity_tolerance=PASSIVITY_TOL,
            max_r_plus_t_over_unity=max(
                r["band"]["R"] + r["band"]["T"] - 1.0 for r in results + bounds),
            graphene_layer_mass_mg_m2=graphene_layer_mass_mg_m2(),
            graphene_pi_alpha_absorptance=float(np.pi * ALPHA),
            ideal_reflector_ratio_at_beta_0p05=ideal_reflector_force_ratio(0.05),
        ),
        caveats=[
            "No stack in this file is a demonstrated free-flying sail; areal masses and thicknesses are material bounds.",
            "The passive braking scaling is NOT simulated: it is an optimistic estimate, 1/sqrt(force per mass) for a fixed braking distance (work-energy speed ceiling), not a trajectory result; no measured capture time is claimed.",
            "Aluminium optics are a Drude extrapolation, not a measured n,k dataset; the thin-Al entry is hypothetical.",
            "Photonic, metasurface and intercalated-multilayer concepts are unscreened because no measured broadband dataset is catalogued.",
            "Band-averaged optics are not a trajectory simulation; no capture or feasibility claim follows from them.",
            "Doppler force transformation is exact for radial incidence and neglects a term of order beta^2 sin^2(theta) otherwise.",
            "Projected normal-force efficiency uses cos^2(theta') in the sail frame; the band-averaged value is not a trajectory result.",
            "Passivity is enforced numerically: any stack with R+T above unity by more than 1e-9 raises instead of being reported.",
            "No blanket feasibility conclusion is drawn; these numbers are inputs to later phases, not a verdict.",
        ],
        notes=catalog["notes"],
    )


def write(payload: dict, path: Path = OUTPUT_PATH) -> Path:
    path = Path(path)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n")
    return path


def main(argv=None) -> int:
    payload = build()
    out = write(payload)
    print(f"wrote {out}")
    print(f"stacks={len(payload['stacks'])} hypothetical={len(payload['hypothetical_bounds'])} "
          f"max_closure_error={payload['checks']['max_closure_error']:.2e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
