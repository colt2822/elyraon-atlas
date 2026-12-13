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

The fit receives time, position and velocity only. Fourth-order central differences estimate acceleration. Log regression assumes a power law. Every fifth estimate is held out. Neighboring estimates share velocity samples. This measures interpolation on synthetic data, not independent evidence for a new law. Check sensitivity to duration and radial coverage.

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
