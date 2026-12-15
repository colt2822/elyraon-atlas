# ATLAS release engineering

This document covers clean installation, the offline source archive, artifact
validation, the local static demo, and release blockers. It does not grant a
license and does not claim ownership of third-party material.

## Clean install

Requirements: Python 3.12 and, for JavaScript tests, Node 22. The default tests
need no GPU and no network access.

```sh
python3 -m venv .venv
.venv/bin/pip install --disable-pip-version-check -r requirements-test.txt
OPENBLAS_NUM_THREADS=1 .venv/bin/python -m pytest -q tests
node --test tests/*.test.js
```

The numerical dependencies are pinned in `requirements.txt`. The Node tests use
only the Node standard library. The Universe browser CI step installs Chromium.
To run the same checks locally, install the browser once and run the suite.

```sh
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/universe_browser.py
.venv/bin/python tests/solar_bundle_browser.py
.venv/bin/python tests/workbench_browser.py
```

The lab includes illustrative research models. Workflow Step advances one node.
Run starts a new search. Settlement checkpoints replay from the original settings.
The orbital study uses synthetic observations. Mars compares a discrete grid
under assumed production rates and launch mass ratios. The results do not
establish the feasibility of a settlement or a mission.

Run the local server with `bash start.sh`, or start an isolated instance with
explicit environment variables. Do not commit `.env` files, API keys, cookies,
`$ATLAS_DB` user databases, caches, or checkpoints.

## Build the source archive

The builder uses a closed allowlist in `tools/release.py`. It never walks the
checkout for extra files, never follows source symlinks, and never overwrites an
existing output path.

```sh
.venv/bin/python tools/release.py /tmp/atlas-source-release
```

The output directory must not already exist. It contains:

- `atlas-source.tar.gz` — deterministic offline source archive rooted at `atlas-source/`
- `SHA256SUMS` — SHA-256 of the archive
- `release-manifest.json` — archive digest and SHA-256 for every archived file

The allowlist includes the ATLAS Python source, the evidence library Python,
required tests and evidence fixtures, the `astra003` source and screening data,
public project documentation, the Node CLI tools, and the assets needed for the
local static Solar demo. Private or inappropriate material is excluded by
construction. The following are never shipped: `runs.sqlite` or any `*.sqlite*`
database, `.env*` files, credentials, virtual environments, caches, `__pycache__`,
`node_modules`, model/trajectory checkpoints, preview screenshots, the competing
`mission003` project, and `CLAUDE_*` concurrent-work notes.

Determinism properties:

- paths are sorted; only allowlisted paths are read;
- tar member times are `0`, owners are `0/0`, names are empty, and regular-file
  modes are normalized (`start.sh` is executable);
- gzip metadata time and filename are fixed;
- output bytes depend only on allowlisted file contents, not on checkout mtimes
  or directory order.

## Validate an artifact

```sh
cd /tmp/atlas-source-release
sha256sum -c SHA256SUMS
.venv/bin/python tools/release.py --verify /tmp/atlas-source-release
tar -tzf atlas-source.tar.gz | sort
```

Run verification from an extracted copy when possible:

```sh
mkdir /tmp/atlas-extracted
tar -xzf atlas-source.tar.gz -C /tmp/atlas-extracted
cd /tmp/atlas-extracted/atlas-source
.venv/bin/python tools/release.py --verify /tmp/atlas-source-release
```

`--verify` checks the archive size and digest, `SHA256SUMS`, the manifest schema,
that every archive member is a regular file under `atlas-source/`, and that the
member set and per-file digests exactly match the manifest. A missing extra
file, a modified byte, a symlink, or a path traversal is an error.

## Local static demo

Build a new demo directory, then serve it only on loopback:

```sh
.venv/bin/python tools/solar_bundle.py /tmp/atlas-solar-demo
.venv/bin/python -m http.server 8000 --bind 127.0.0.1 --directory /tmp/atlas-solar-demo
# open http://127.0.0.1:8000/
```

The exporter also refuses symlinks and existing output paths. It copies a fixed
allowlist of demo assets plus `LICENSE`, `ATTRIBUTION.md` and `MODDING.md`, and
reports offline links rather than fetching remote content. A deterministic ZIP
with a top-level `demo/` directory is available too:

```sh
.venv/bin/python tools/solar_bundle.py --zip /tmp/atlas-solar-demo.zip
```

Both forms exclude `CLAUDE_*`, `mission003`, `.git`, caches, checkpoints,
preview screenshots and scratch planning files by construction. Do not publish
the demo, upload it to a host, or add analytics, calls to action, advertising,
or remote fetches without a separate reviewed decision.

## Licensing and ownership blockers

ATLAS original code and documentation are licensed under the
[PolyForm Noncommercial License 1.0.0](LICENSE): personal, educational,
research and noncommercial modding/forking use is permitted; commercial resale
or commercial redistribution of forks requires separate written permission from
the licensor. That license does not cover third-party material. Do not assume
ownership of the project name, reports, data, images or third-party assets.
See [ATTRIBUTION.md](ATTRIBUTION.md) for documented third-party provenance and
the items still flagged unverified:

1. Provenance and redistribution permission for the `astra003` inputs, reports,
   and any derived numerical material. Screening output is not a hardware
   qualification and does not establish ownership.
2. Separate notices for third-party data and media: Solar System Scope render
   maps are attributed under CC BY 4.0; JPL/Horizons vectors and other public
   sources retain their own terms; stellar and material values keep their cited
   papers and database notices. Several items remain unverified.
3. Confirmation of the exact Pluto PIA19956 source file and per-image texture
   matching, plus JPL/Horizons redistribution terms.
4. Trademark, name, and contributor-agreement review. A contributor must not
   relicense material they do not own.
5. Confirmation that excluded concurrent work (`CLAUDE_*`) and the competing
   `mission003` project remain outside this release and are not relicensed here.

Until the third-party verification items close, treat those assets as included
for local, offline, noncommercial review only.

## Separate data notices

Code and data are not covered by the same assumptions:

- **ATLAS code and documentation:** licensed under the PolyForm Noncommercial
  License 1.0.0 (see [LICENSE](LICENSE)); preserve the Required Notice line and
  license terms with copies.
- **Evidence and `astra003` reports:** deterministic screening outputs with
  stated assumptions and limits. They are not measurements, flight data, or
  proof of feasibility, and are not relicensed by inclusion.
- **Third-party media and catalog data:** the Solar System Scope textures require
  CC BY 4.0 attribution; JPL/Horizons and published material retain their own
  terms. These notices must travel with any permitted redistribution.
- **User data:** local SQLite databases, exports, provider credentials, and
  community-test records are never part of the source archive. Community counts
  are collected only as anonymized aggregates with consent.

## CI contract

CI installs the test requirements and runs pytest and Node tests on CPU.
It builds and verifies the archive and standalone demo ZIP before installing
Chromium for browser acceptance. Solar reload uses a loopback static server
with remote requests blocked. Closing that server also removes access to the
demo. Do not publish artifacts, call providers or upload user data in CI.
