# ATLAS v0.5 numerical review

The historical Mission 13 capture is sensitive to the radiation model. Keeping the original parameters and using relativistic radiation pressure changes the outcome to a flyby at 1303.607 km/s asymptotic outbound speed.

Three DeepSeek reviews each covered the initial encounter, revised force law and related orbital and discovery calculations. Review suggestions conflicted on units and boost factors. The implementation uses numerical checks to settle those questions. The discovery fit now separates training and test velocity samples across the differentiation window.

## Reproduction

Run `OPENBLAS_NUM_THREADS=1 nice -n 15 .venv/bin/python -m unittest discover -s tests`. In Research Center select 5.01 and 5.20 stellar radii in turn, run validation and export the reports. The selected cases and their trajectory inputs are shown in Research Center and recorded in each exported report.

- Uniform-disk radiation moments and a separate eight-ray integration agree across 405 combinations with maximum scaled discrepancy about 1.22 × 10⁻¹⁴. Both use the same physical assumptions. The quadrature applies to full illumination.
- Polar DOP853 and Cartesian RK45 integrations compare the first radial turn, angular momentum, energy sign and periapsis. Bound, clear trajectories also undergo one numerical Kepler orbit to check closure. Peak telemetry uses 301 samples.
- The retuned 5.01 R★ case takes 97.023 years under the fixed-distance convention. One second of continued steering after the nominal turn violates the 5 R★ clearance. At 5.20 R★ the modeled time is 98.954 years.
- The combined polar screen varies offset by ±0.001 R★, speed by ±0.001 percentage points of c and cap angle by ±0.1°, including center values. Counts require binding, clearance and under 100 years. At 5.20 R★, 27 of 27 pass at one second and 16 at two seconds. These counts describe a deterministic grid. Material changes and heating are separate tests.

Launch, material survival, sail mechanics, gradual stow and binary motion remain unresolved. Travel estimates add full encounter time to cruise over 4.36 ly, double counting the final segment. The [Akeson et al.](https://arxiv.org/abs/2104.10086) barycentric motion estimate is displayed separately. These results establish numerical consistency within an idealized model.
