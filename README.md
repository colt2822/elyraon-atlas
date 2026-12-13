# ATLAS · Orbital sandbox

Run ./start.sh and open http://127.0.0.1:8137. The existing virtual environment is ready on this machine. For a new installation use Python 3.12, python3 -m venv .venv and .venv/bin/pip install -r requirements.txt.

The low-priority loopback server serializes simulations and limits numeric libraries to one thread. No inference server, scheduled jobs or GPU training launch on startup. Optional chat uses an already running OpenAI-compatible endpoint on 127.0.0.1 port 8138 with model alias atlas-local. Only a submitted question and the saved summary go there. Optional DeepSeek comparisons in Discovery lab use atlas/provider.py and require an existing DEEPSEEK_API_KEY or the local Hermes profile.

## Try it

1. Run with the default speed ratio 1.1. Drag the view, scrub time and inspect the fitted exponent.
2. Set speed ratio to 1 and rerun. One constant radius cannot distinguish the exponents. Restore a saved run from the header.
3. Select Simulate transfer. Scrub to the last frame. The default destination is 1.524 AU, roughly the orbital radius of Mars. Timing and alignment with an actual planet are outside this model.
4. Export the current saved run as JSON. The menu shows the last 50. All records remain in runs.sqlite. Use ATLAS_DB and ATLAS_PORT for isolated instances.

## Numerical scope

Newtonian point star fixed at the origin. Gravitational parameter is 4π² times stellar mass in solar units. Length in AU and time in Julian years. DOP853 with 721 evenly spaced output samples per run. Sample columns are time, x, y, z, vx, vy, vz, acceleration magnitude, specific energy, specific angular momentum magnitude. Dotted ellipse is the analytic conic. The solid path connects computed points, so long spans may undersample rapid motion. Body sizes and sky are illustrative.

The fit receives time, position and velocity only. Fourth-order central differences estimate acceleration. Log regression assumes a power law. New runs reserve the final fifth and exclude four boundary estimates so velocity samples never overlap between sets. Legacy runs used every fifth estimate with overlap. Both measure performance on synthetic data. Check sensitivity to duration and radial coverage.

The separate Brent root search finds a tangential departure from circular speed with a specified opposite apsis. Only the departure speed change is included. The vis-viva comparison uses equivalent orbital relations. Tests also integrate to the predicted arrival. No second burn, planetary gravity, radiation pressure or interstellar braking is included.

## Verification

- OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -v
- Optional browser checks require Playwright and Chromium. Run .venv/bin/python tests/browser.py from this Git checkout. Set CHROME to a local Chromium executable if needed. Tests use a temporary database on port 18137.
- The branch contains reviewed code. Original DeepSeek drafts were excluded because they contained unit and interface errors.

## Discovery lab v0.2

Open http://127.0.0.1:8137/discovery and choose **Run all six locally**. The six tasks run sequentially, with no model or GPU required. The journal shows the last 100 records. Select a row for its plot, training scores and verification. A rejected fit is the intended outcome on noise and the unfamiliar waveform.

- Hidden law draws from four two-term families with random coefficients. Orbital gravity differentiates velocities on one simulated orbit and tests on another. Period measures a return crossing with numerical integration. Escape speed samples the textbook expression directly. Except for gravity, evaluation radii lie outside the training range.
- The search subprocess receives anonymous numeric pairs on standard input. Its 13 fixed terms yield 91 one- and two-term subsets. It fits coefficients by scaled least squares and ranks by residual norm divided by signal norm, rounding to seven decimal places before preferring fewer terms. Thresholds use unrounded scores.
- Optional **Compare DeepSeek** makes one paid request for three term sets on an individual run. Only training pairs, instructions and term IDs are sent. ATLAS validates IDs and never executes generated text. DeepSeek and a seeded random shortlist each select among three entries using the same locally fitted candidate scores. This compares selection quality, not compute costs. An invalid response leaves the local result intact.
- After selection, a separate scalar evaluator checks unseen points. Relative RMS must be at most 1e-5 and maximum absolute residual divided by maximum absolute signal at most 1e-4. This checks prediction on finite synthetic samples, not uniqueness, dimensions, or scientific novelty.
- Export includes all observations, candidate scores, coefficients, proposals, numeric checks and a dataset digest. Replay regenerates observations from the seed, reuses saved suggestions without a provider call, and compares digest, rankings and checks exactly. Dependency changes can affect exact matches. The process boundary separates inputs logically. The same OS user can read generators and completed journal records. This is not secure holdout isolation.
- Reproduce the local stress test with OPENBLAS_NUM_THREADS=1 nice -n 15 .venv/bin/python -m atlas.benchmark. It directly exercises ranking and verification on seeds 0–99 for each of three synthetic tasks. This bypasses the subprocess and journal to keep the test inexpensive.

## Interstellar lab v0.3

Open http://127.0.0.1:8137/interstellar. Run a fixed-speed mission or **Search 4,096 approaches**, then select **Fly selected approach**. The original mission and the flown candidate are separate history entries. Mission JSON includes inputs, sampled trajectory, energy check, literature numbers and any search summary. The last 50 entries appear in the menu. The service makes no provider calls for these simulations.

### Model and units

- The default sail is 100,000 m² at 0.85 mg/m² plus 1 g payload, or 86 g total. This is the idealized graphene-class scenario of [Heller, Hippke and Kervella (2017)](https://arxiv.org/pdf/1704.03871), section 2.1. The nominal loading is an assumption, not a qualified material. Coast mode omits sail mass and disables radiation pressure.
- Stellar tuples in atlas/interstellar.py are approximate distance in light years, luminosity, radius and mass in solar units. A uses 4.36, 1.56, 1.224, 1.10. B uses 4.36, 0.56, 0.863, 0.91. Proxima uses 4.246, 0.0017, 0.154, 0.122. These illustrative inputs combine the 2017 catalog luminosities for A and B with rounded stellar parameters. See [original paper](https://arxiv.org/pdf/1701.08803) and [A/B interferometry](https://arxiv.org/abs/1610.06185). These are stationary stars, with no ephemeris or planetary dynamics.
- For beta = v/c, Earth time in years is distance in light years divided by beta. Ship time is Earth time divided by gamma. Energy in joules is (gamma − 1) m c². Cruise omits departure acceleration, time spent in the encounter and light travel time for returning data.
- The planar encounter starts 500 stellar radii away with a transverse offset and velocity parallel to +x, corrected for gravitational potential. Light is switched on only at entry. The optical force magnitude per area uses Eq. 2 of the optimized paper, L [1 − (1 − (R/r)²)^(3/2)] / (3 π c R²), multiplied by cos²(pitch) along the sail normal. Pitch is fixed relative to radial. This angular approximation neglects detailed illumination across the stellar disk. Gravity continues after instant stow at the first radial turn. Velocities at infinity follow from specific Kepler energy. A bound classification does not certify orbit insertion. The outbound display stops at 500 radii or after 2,000 R/v∞ time units, or at surface contact.
- Heat uses absorbed fraction in ppm times L cos(pitch)/(4πr²) balanced against two emitting faces at 2 ε σSB T⁴. Heating feeds a rejection threshold only. Thermal inertia, absorption corrections to force, spectral response, structural loads and relativistic optical effects are omitted. Interpret fast encounters as exploratory. The map enlarges distant stars for visibility and is auto-scaled. Encounter samples contain seconds from entry, x and y in stellar radii, km/s, equilibrium kelvin and photon acceleration in m/s². Zeros after stow mean inactive sail.
- A 64×64 grid covers offsets 0.1–60 stellar radii and pitches −15° to 65°. Midpoint integration screens on first turn, minimum 5 R and peak heat. Up to six lowest outbound energy candidates receive DOP853 checks. The best surviving candidate is rerun with tighter tolerances and checked against integrated mechanical work. Grid sampling may miss better trajectories. It does not model multi-star deflection constraints or optimize terminal velocity direction.
- Eq. 2 gives an integral of 0.298995956 at 5 R, consistent with the paper's rounded 0.299. ATLAS integrates from infinity for this radial comparison only. With the adopted A inputs and nominal total loading, the result is 13,137 km/s, 1.69% above the Table 2 single-star value 12,919 km/s. Different inputs and radial versus numerical trajectories prevent an exact replication claim. The published 17,050 km/s route uses successive assists. A single-star exit-speed reduction at fixed arrival speed is not an improvement on that result.

## Mission 001 · v0.4

Open /interstellar and press **Run Mission 001**. This runs a bounded deterministic experiment on the default Alpha Centauri A sail, regardless of edits in the form. There are no training jobs or external requests. Export the record for the selected profile, reverse trials, faster alternative, perturbations and independent checks. Clicking Simulate mission replays only the displayed inputs.

- Mission #12 used 2% c, pitch 47.22222222222222° and offset 21.96825396825397 stellar radii. Its handoff was at 11.787 R★ and its actual periapsis at 5.330 R★. Old exports are preserved. The viewer derives the minimum from legacy records and hides candidates violating the limit. Version 4 distinguishes stow from minimum radius. Both the fixed-angle optimizer and the new experiment enforce post-stow clearance. Bound orbits with eccentricity below 0.995 are displayed for a complete period using the analytic ellipse. More eccentric cases retain the limited numerical preview.
- Steering uses pitch(r) = pitch_cap × min(1, 5.01 R★ / r)^n. Exponent zero keeps a constant angle. Thermal verification checks the limiting radius and the interior maximum where n θ tan(θ) = 2, with θ in radians. Instant sail stow at the first radial turn is an idealization.
- Reverse integration starts at 5.01 R★ with tangential speed 1.2 times circular. At 500 R★ the velocity and angular momentum determine the incoming asymptotic speed and offset. The solver sweeps cap angles and exponents, then refines near the fastest. This restricted family and terminal state do not establish a maximum possible speed. A separate 40° / 10 profile was chosen after exploratory perturbation tests, with a 35° / 10 fallback.
- Each selected case runs forward in dimensionless Cartesian coordinates with DOP853 and independently in SI polar coordinates with RK45. The latter integrates a complete gravity-only period. Checks include negative specific energy, temperature, periapsis of at least 5 R★, relative period agreement to 1e-5, radial agreement to 1e-6 R★, dimensionless work residual under 1e-7 and positional closure below the greater of 10 metres or 1e-8 times semimajor axis. The solvers share the physical assumptions.
- The 27 cases cross three offsets, three speeds and three pitch caps. Steps are 0.001 R★, 0.001 percentage points of c and 0.1°. The sub-century test adds the full entry-to-stow time to the 4.36 ly cruise estimate, conservatively counting the final distance twice. It excludes launch and post-capture orbit time. This is a tuned simulation test. The century margin is small relative to potential model errors. No material qualification, actual navigation accuracy, relativistic radiation force, finite steering/stow time, stellar motion or independent record claim is implied.

## Solar explorer and Research Center

Open [/solar](http://127.0.0.1:8137/solar), pick a body and click its portrait. Drag or use the arrow keys to turn it. Change the light angle to inspect the terminator. Globe lighting, orientation, apparent sizes, dust and sky are illustrative. The simultaneous-position signal delay ignores motion during light travel. The approximate [JPL elements](https://ssd.jpl.nasa.gov/planets/approx_pos.html) and interpolated [Horizons](https://ssd.jpl.nasa.gov/horizons/) Pluto vectors support exploration. The regression test checks all nine positions at J2000 only. Run `.venv/bin/python tests/solar_browser.py` with Playwright and Chromium.

[Render maps from Solar System Scope](https://www.solarsystemscope.com/textures/) are used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). ATLAS scales, composites and shades them in the solar and flight views. [Pluto in extended color](https://science.nasa.gov/photojournal/pluto-in-extended-color/) is credited to NASA/JHUAPL/SwRI.

Open [/research](http://127.0.0.1:8137/research) to replay the original design and test retuned trajectories. Each run stores a local report with its inputs and numerical checks. The original Interstellar view preserves the historical model. See [numerical review](MATH_AUDIT.md) and [independent reproduction brief](CLAUDE_ATLAS_REVIEW.md).
