# Independent reproduction of ATLAS Mission 13

Please build an independent, CPU-only calculation from this specification. Before recording your predictions, read only this brief. Work in a temporary directory outside the repository. Use one thread, low priority and no GPU. Leave the server, training and project files untouched.

## Inputs

Work in SI in the rest frame of a fixed, spherical α Centauri A. Use Newtonian gravity with μ = 1.10 × 1.3271244e20 m³/s², R = 1.224 × 6.957e8 m, luminosity L = 1.56 × 3.828e26 W and c = 299792458 m/s. Use a 100000 m² sail at 0.85 mg/m², plus 1 g payload. Assume 100 ppm absorption, specular reflection of the remainder, two faces at emissivity 0.8, instantaneous symmetric thermal reradiation and constant rest mass.

| Case | Incoming speed as percent of c | Entry offset b in units of R |
| --- | ---: | ---: |
| Mission 13 | 4.365173083222335 | 1.0129121632256204 |
| A | 4.493810435422738 | 0.994629022507108 |
| B | 4.406149543804927 | 0.7613581886464827 |

Start at (−√(500²−b²), b) × R and move along +x at √(v∞² + 2μ/(500R)). Begin light pressure there. Use a uniform disk of bolometric radiance L/(4π²R²) with angular radius asin(R/r) centered on the outward radial photon direction.

Derive the photon momentum exchange in the instantaneous sail rest frame. Use a rotation-free boost from the star frame, then express the sail normal in the boosted coordinate axes as cos(a) eᵣ + sin(a) eθ. Here eᵣ uses the star-frame position components, eθ is its counterclockwise perpendicular and a = 40° × min(1, 5.01R/r)¹⁰. Convert the rest-frame force to star-frame coordinate acceleration. Add Newtonian gravity. Explain the assumptions and check the zero-velocity and radial point-source limits.

## Deliverable

1. Find the first zero of radial velocity. Switch off sail forces at that event. Repeat with one and two seconds of continued steering and illumination before switching off.
2. Report stow radius, signed tangential speed, specific orbital energy, peak equilibrium temperature, minimum future radius and either outbound speed at infinity or orbital period. Flag passage below 5R or above 450 K. Repeat with tighter tolerances and report convergence.
3. Save your predictions and code before reading any ATLAS results. Then compare with local GET endpoints http://127.0.0.1:8137/reports/1 and http://127.0.0.1:8137/reports/2. Check target fields 5.01 and 5.20 respectively. Each report contains original, tuned and delays. Delay rows apply to tuned only. Distinguish numerical differences from differences in physics. Include reproducible commands and the most consequential assumption to test next.
