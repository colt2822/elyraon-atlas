# ATLAS attribution, provenance and rights status

This inventory records the third-party data, textures and provenance for ATLAS.
ATLAS original source code, tests, website files and project documentation are
licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE). That license
does **not** grant rights to third-party material, and nothing in this document
claims ownership of any third-party code, data, report, image or asset.

Personal, educational, research and other noncommercial use — including
noncommercial mods, packs, extensions and forks — is permitted under the
project license. Commercial resale or commercial redistribution of forks or
derivative works requires separate written permission from the licensor.
Third-party assets remain under their own terms and must be attributed as
described below. See [MODDING.md](MODDING.md) for community mod licensing.

## Project code and documentation

ATLAS original source code, tests, website files and project documentation are
licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE). The
`Required Notice:` line in the license file must be preserved with copies.
Third-party material listed in this document is excluded from that license and
retains its own terms. The project name and marks are not licensed for
confusing or endorsement-style use.

## Textures and imagery

The standalone Solar export and the source archive ship the following decoded
images. Their packaged bytes and SHA-256 digests are recorded in the delivery
`NOTICES.md` (when present) and in the export `manifest.json`.

| Asset | Recorded source | Recorded terms / credit | Known modification | Verification flag |
|---|---|---|---|---|
| `web/textures/pluto.jpg` | [Pluto in extended color, PIA19956](https://science.nasa.gov/photojournal/pluto-in-extended-color/) | NASA/JHUAPL/SwRI credit | Distributed as a 1280 × 640 RGB copy; any resize from the upstream file is unverified | **UNVERIFIED**: confirm the exact upstream source file and any separate conditions on this image |
| `web/textures/earth_daymap.jpg`, `earth_nightmap.jpg`, `earth_clouds.jpg`, `mars.jpg`, `mercury.jpg`, `venus_atmosphere.jpg`, `jupiter.jpg`, `saturn.jpg`, `saturn_ring_alpha.png`, `uranus.jpg`, `neptune.jpg`, `sun.jpg`, `stars_milky_way.jpg` | [Solar System Scope render maps](https://www.solarsystemscope.com/textures/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | ATLAS scales, composites, projects, shades and masks maps in the solar, universe and flight views | **PARTIALLY VERIFIED**: retain the collection credit and record transformations and attribution; per-image matching to upstream originals (including the ring mask and sky) remains **UNVERIFIED** |

The packaged `solar.html` also carries the Solar System Scope CC BY 4.0 credit
and the NASA/JHUAPL/SwRI Pluto credit. External links are disabled in the
standalone export, so the credits travel in the packaged bundle's
`ATTRIBUTION.md` beside the demo.

## JPL / Horizons and catalog data

- `web/planets.json` uses [JPL approximate planetary positions](https://ssd.jpl.nasa.gov/planets/approx_pos.html)
  (Table 1 Keplerian elements, 1800–2050) for the eight planets. ATLAS applies
  J2000 ecliptic coordinates and finite-difference speeds. **UNVERIFIED**: JPL
  terms still need review for redistribution.
- `web/tracks.json` stores [JPL Horizons](https://ssd-api.jpl.nasa.gov/doc/horizons.html)
  vectors with rows ordered JD TDB, x, y, z, vx, vy, vz. Documented query
  settings: `CENTER=500@10`, `EPHEM_TYPE=VECTORS`, `VEC_TABLE=2`,
  `OUT_UNITS=AU-D`, geometric ecliptic J2000 coordinates,
  `STOP_TIME=2051-01-01`, plus a final `TLIST=2470172` sample. Cartesian
  components are rounded to ten decimal places. Targets and source solutions:
  Voyager 1 (`-31`, 60 d step, `Voyager_1_ST+refit2022_m`), Ceres (`1;`,
  90 d step, JPL #48), Eris (`136199;`, 365 d step, JPL #103) and Halley
  (`90000030`, 30 d step, JPL #75). The viewer uses cubic Hermite interpolation
  without extrapolation; the Voyager path includes model predictions.
  **UNVERIFIED**: verify the terms for each Horizons source before
  redistribution.
- `web/network-model.js` uses rounded [JPL physical parameters](https://ssd.jpl.nasa.gov/planets/phys_par.html),
  [gravitational parameters](https://ssd.jpl.nasa.gov/astro_par.html),
  [satellite physical data](https://ssd.jpl.nasa.gov/sats/phys_par/) and
  [satellite orbital elements](https://ssd.jpl.nasa.gov/sats/elem/), plus
  published Eris–Dysnomia system mass and circular Hill-radius references
  recorded in `docs/SCIENCE.md`. Those sources retain their own terms.
  **UNVERIFIED**: confirm redistribution terms for each source.

## Citations and published inputs

`docs/SCIENCE.md`, `MATH_AUDIT.md`, `ASTRA_003_AUDIT.md` and module docstrings cite
published papers and databases for stellar parameters, sail assumptions,
optical materials, propulsion bounds and orbital data. These citations are
provenance records, not redistribution permission. Cited works include Akeson
et al. (2021), Heller/Hippke/Kervella (2017), Atwater et al. (2018), Ilic et
al. (2018) and the JPL/Horizons references above. **UNVERIFIED**: review each
work's terms before redistributing derived material.

## `astra003` provenance

`atlas/evidence/astra003/` contains the ASTRA003 screening pilot: Python
source, `materials.json`, `optics.json`, and deterministic report files under
`reports/`. The pilot was implemented for the Mission 003 audit and shares
trajectory code with the evidence library; `ASTRA_003_AUDIT.md` records its
assumptions, limits and citations. It reuses Akeson et al. (2021) measured
stellar inputs and the optical references noted in the audit. Screening output
is not a hardware qualification, a measurement or a claim of mission
feasibility. **UNVERIFIED**: provenance and redistribution permission for these
inputs, reports and derived numerical material remain unresolved; the project
license does not relicense them.

The independent `atlas/evidence/mission003` and `tests/evidence/mission003`
directories, `CLAUDE_*` concurrent-work notes, model/trajectory checkpoints,
local databases, preview screenshots, caches and virtual environments are
**excluded** from the source archive, the standalone demo and the standalone
ZIP. Sealed evidence files retain a few internal document-reference strings so
their recorded hashes remain intact; those referenced documents are not
shipped. Excluded concurrent work is not relicensed by the project license.

## Packaging notices

The deterministic source archive (`tools/release.py`) and the standalone Solar
bundle/ZIP (`tools/solar_bundle.py`) include `LICENSE`, `ATTRIBUTION.md` and
`MODDING.md`. Both use closed allowlists and reject `CLAUDE_*`, `mission003`,
`.git`, caches, checkpoints, preview screenshots and scratch planning files.

## Resolved and open rights items

### Resolved

1. **Root license and copyright statement.** ATLAS original code and docs are
   licensed under the PolyForm Noncommercial License 1.0.0 in [LICENSE](LICENSE).
   The Required Notice line is `Copyright (c) 2026 ATLAS contributors`.
   Noncommercial mods, packs, extensions and forks are permitted; commercial
   resale of forks requires separate written permission from the licensor.
2. **Excluded concurrent work.** `CLAUDE_*` notes and the competing
   `mission003` project remain outside all packages and are not relicensed.

### Open — owner review and verification still needed

1. **Pluto image (UNVERIFIED).** Confirmation of the exact Pluto PIA19956
   source file and any separate conditions attached to that image.
2. **Solar System Scope textures (UNVERIFIED).** Per-image matching of every
   texture (including the ring mask and sky) to its original, with recorded
   transformations and CC BY 4.0 attribution retained.
3. **JPL/Horizons and catalog data (UNVERIFIED).** Verification of JPL/Horizons
   terms and catalog data redistribution, including retention of query
   parameters recorded in `docs/SCIENCE.md`.
4. **`astra003` and cited inputs (UNVERIFIED).** Provenance and redistribution
   permission for `astra003` inputs, materials and optics data, reports and
   derived numerical material, plus the cited papers and databases.
5. **Trademark and contributor agreements.** Trademark, project-name and
   contributor-agreement review. A contributor must not relicense material
   they do not own.
6. **Public release decision.** Choice of whether and how to publish or deploy
   the demo or archives. Until these open items close for third-party material,
   treat those assets as included for local, offline, noncommercial review and
   do not represent them as cleared for commercial redistribution.
