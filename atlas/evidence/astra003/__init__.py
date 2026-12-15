"""Mission 003 evidence: isolated pilot phases, screening only.

Owner: DeepSeek (implementer). This package is deliberately self-contained: it
imports only physical constants and the shared dynamics kernel and does not
touch the trajectory, verdict or report machinery.

Each module is an isolated pilot phase, runnable on its own:

* ``optics`` -- phase 1: real broadband thin-film materials screening.
* ``system`` -- phase 2: retuning, far-field light, companion and convergence.
* ``mechanisms`` -- phase 3: screening-only comparison of isolated steering
  mechanisms (baseline, furling, switching, edge rotation, drift) over a
  20 nominal period horizon. No mechanism is proven and 20 orbits are not
  verified; each case reports its own reached periods and revolutions.

Run one phase at a time, for example::

    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 nice -n 19 \
        .venv/bin/python -m atlas.evidence.astra003.mechanisms

The CLIs write deterministic JSON under ``atlas/evidence/astra003/reports/``.
These are screening calculations, not feasibility conclusions.
"""
