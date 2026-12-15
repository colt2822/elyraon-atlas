"""Physical constants and stellar inputs, each with units, uncertainty and provenance."""
from dataclasses import dataclass

from .units import Q


@dataclass(frozen=True)
class Constant:
    value: float
    unit: str           # key of units.UNITS
    sigma: float        # 1-sigma; 0 means exact by definition
    source: str

    @property
    def q(self):
        return Q.of(self.value, self.unit)


IAU = "IAU 2015 Resolution B3 nominal value (arXiv:1510.07674); exact conversion constant"
C = Constant(299792458.0, "m/s", 0, "SI definition of the metre")
SIGMA_SB = Constant(5.670374419e-8, "W/m2/K4", 0, "CODATA 2018, exact from h, k, c (rounded)")
L_SUN = Constant(3.828e26, "W", 0, IAU)
R_SUN = Constant(6.957e8, "m", 0, IAU)
GM_SUN = Constant(1.3271244e20, "m3/s2", 0, IAU)
AU = Constant(1.495978707e11, "m", 0, "IAU 2012 Resolution B2")
JULIAN_YEAR = Constant(365.25 * 86400, "s", 0, "IAU")
LIGHT_YEAR = Constant(9.4607304725808e15, "m", 0, "c * Julian year")

KERVELLA = "Kervella et al. 2017, A&A 597, A137 (arXiv:1610.06185)"
AKESON = "Akeson et al. 2021, AJ 162, 14 (arXiv:2104.10086) Table 8"
HHK = "Heller, Hippke & Kervella 2017 (arXiv:1704.03871) Table 2 / ATLAS atlas/interstellar.py"

# alpha Centauri A.  L, R in nominal solar units; M in nominal solar mass parameters.
STARS = {
    "atlas": dict(
        L=Constant(1.56, "1", float("nan"), HHK + "; no uncertainty quoted"),
        R=Constant(1.224, "1", float("nan"), "value used by Heller & Hippke 2017 (arXiv:1701.08803); Kervella gives 1.2234"),
        M=Constant(1.10, "1", float("nan"), "rounded catalogue value"),
        distance_ly=Constant(4.36, "1", float("nan"), "ATLAS README"),
    ),
    "kervella2017": dict(
        L=Constant(1.521, "1", 0.015, KERVELLA + " Eq. 14"),
        R=Constant(1.2234, "1", 0.0053, KERVELLA + " Eq. 11"),
        M=Constant(1.1055, "1", 0.0039, AKESON + ", column quoting Kervella et al. 2016"),
        distance_ly=Constant(3.261563777 / 0.74717, "1", 0.004, KERVELLA + " parallax 747.17 mas"),
    ),
    "akeson2021": dict(
        # The paper quotes L = 1.5059 +/- 0.0019.  That is smaller than the ~1% error of the
        # bolometric flux it is built on (27.16 +/- 0.27e-9 W/m2, Boyajian 2013, as listed by
        # Kervella 2017), so the flux-limited 1% is used here.
        L=Constant(1.5059, "1", 0.015, AKESON + " (sigma widened to the 1% flux error)"),
        R=Constant(1.2175, "1", 0.0055, AKESON),
        M=Constant(1.0788, "1", 0.0029, AKESON),
        distance_ly=Constant(3.261563777 / 0.75081, "1", 0.0022, AKESON + " parallax 750.81 mas"),
    ),
}

# Companion and system quantities (Akeson 2021 Table 8 unless noted).
ALPHA_CEN_B = dict(
    M=Constant(0.9092, "1", 0.0025, AKESON), L=Constant(0.4981, "1", 0.005, AKESON + " (1% flux error)"),
)
ORBIT = dict(
    a_arcsec=17.4930, e=0.51947, period_yr=79.762, parallax_arcsec=0.75081,
    pm_ra_masyr=-3639.95, pm_dec_masyr=700.40, pm_sigma_masyr=0.42, rv_kms=-22.3796, source=AKESON,
)
# Nair et al. 2008, Science 320, 1308 (arXiv:0803.3718): monolayer graphene, visible light.
GRAPHENE = dict(absorption=0.023, reflectance_max=0.001, source="Nair et al. 2008, arXiv:0803.3718")
