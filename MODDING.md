# Modding ATLAS

ATLAS welcomes community mods, packs, profiles and extensions. The project is
built so that community data can travel as plain JSON: it can be inspected,
diffed, validated, tested and replayed offline without loading executable code.
You do not need to modify ATLAS source files to build a useful mod.

Start with [MODS.md](MODS.md) for a short worked crew-profile example. This
guide covers the full mod structure, available formats, safety rules and
licensing.

## What you can build

| Kind | Format | Entry point |
| --- | --- | --- |
| Crew profile mod | `atlas.crew-mod` v1 JSON envelope, or a bare profile map like `web/crew.json` | `tools/atlas-mod.cjs` / `python -m atlas.mods` |
| Scenario bundle | `atlas.scenario` JSON exported from the Solar workbench | Export / import in `/solar`; `web/scenarios.js` |
| Exchange data pack | `x1.exchange.manifest/1` JSON manifest | `python -m atlas.exchange`; see [catalog/EXCHANGE.md](catalog/EXCHANGE.md) |
| Fork or pack of ATLAS | Source or data copy under the project license | See [LICENSE](LICENSE) and [ATTRIBUTION.md](ATTRIBUTION.md) |

### Data-only by design

Mods are **data only**. The loader validates field names, types, ranges and
sizes, and rejects unknown keys, symlinks and oversized files. It never runs
JavaScript, Python, shell commands, native libraries or network fetches from
mod data. There is currently no executable plugin or extension API. Do not
try to smuggle executable hooks into a profile, scenario bundle or pack:
fields that would request `executable`, `scripts`, `native` or `network`
permissions are denied unconditionally.

## Mod structure

A small, portable mod layout looks like this:

```
my-atlas-mod/
  README.md          # what it changes, author, compatibility, test notes
  LICENSE            # license for your own original data
  crew-mod.json      # optional: atlas.crew-mod v1 profile catalog
  scenario.json      # optional: exported atlas.scenario bundle
  pack.json          # optional: x1.exchange.manifest/1 pack manifest
```

A crew profile mod is either a bare profile map:

```json
{
  "Human": { "unit": 90, "support": 450, "daily": 4 },
  "MyCrew": { "unit": 120, "support": 20, "daily": 1 }
}
```

or a versioned envelope:

```json
{
  "format": "atlas.crew-mod",
  "version": 1,
  "profiles": {
    "MyCrew": { "unit": 120, "support": 20, "daily": 1 }
  }
}
```

Profile rules:

- Each profile name matches `^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$`.
- Up to 64 profiles per mod file; the file must be regular, UTF-8, at most
  1 MiB, and must not be a symlink.
- `unit`, `support` and `daily` are JSON numbers in kilograms, each from `0`
  to `1000000000000`. `daily` is per crew-day.
- Unknown properties are rejected. `__proto__` and `constructor` names are
  rejected.
- The envelope may contain only `format`, `version` and `profiles`.

Use the Node CLI (or its Python wrapper) to create and check a mod:

```sh
node tools/atlas-mod.cjs init my-mod.json
node tools/atlas-mod.cjs validate my-mod.json
node tools/atlas-mod.cjs test my-mod.json
node tools/atlas-mod.cjs build my-mod.json my-bundle.json
# The same commands through Python:
python -m atlas.mods validate my-mod.json
```

`init` never overwrites an existing file. `test` validates and runs pack /
unpack self-checks. `build` writes a deterministic `atlas.scenario` bundle.
Then open `/solar`, export your current plan first, and import `my-bundle.json`
under **Verified bundles**. The SHA-256 hash in a bundle detects changed bytes;
it does not prove who wrote the mod. Verify the author separately.

Scenario bundles are produced by the Solar workbench **Export** button. They
contain the engine id, format/version, plan, profiles, parent hash and a
SHA-256 digest. Import verifies the digest before replacing the active plan;
invalid or tampered bundles leave saved data unchanged. Forking creates a child
bundle with a new hash and `parentHash` pointing at the parent.

Exchange packs use a manifest with required `license`, `attribution` and
`provenance` strings plus `id`, `version` (SemVer, immutable), `kind`, `units`,
`api_compatibility`, `dependencies`, `permissions`, `test_fixture` and
`sha256`. Executable, script, native and network permissions are forced to
`false`. See [catalog/EXCHANGE.md](catalog/EXCHANGE.md) for the pack schema,
curator workflow and `ScenarioLock` integrity rules.

## Packaging and sharing

- Keep mods and packs free of secrets, `.env` files, credentials, personal
  data, SQLite databases, caches, checkpoints and preview screenshots.
- Do not include `CLAUDE_*` notes, the excluded `mission003` project, `.git`
  directories or scratch planning files in a pack or ZIP.
- The repository's release builder and standalone ZIP builder use closed
  allowlists. They include `LICENSE`, `ATTRIBUTION.md` and `MODDING.md` with
  packaged copies, and exclude the internal paths above.
- Share mods as JSON files or patches with a short README that states the
  compatibility version and the exact commands you ran to validate and test.

## Licensing and attribution

- **ATLAS original code and documentation** is licensed under the
  [PolyForm Noncommercial License 1.0.0](LICENSE). Personal, educational,
  research and other noncommercial use is permitted, including noncommercial
  mods, packs, extensions and forks. Commercial resale or commercial
  redistribution of a fork or derivative requires separate written permission
  from the licensor. See [LICENSE](LICENSE) for the full terms, including the
  notice and source-sharing conditions.
- **Your original mod data** (profiles, scenario values, pack metadata and
  docs you author) remains yours. You may choose a license for it, but if your
  mod is a fork or derivative of ATLAS or includes ATLAS files, you must keep
  the ATLAS license notice and `Required Notice:` line, and you may not add
  restrictions that conflict with the project license. Commercial resale of an
  ATLAS fork without permission is not permitted.
- **Third-party assets and data** — NASA/JPL Horizons vectors, JPL physical
  parameters, Solar System Scope textures (CC BY 4.0), the Pluto image and
  cited papers — are **not** relicensed by the ATLAS license. They retain their
  own terms. Keep [ATTRIBUTION.md](ATTRIBUTION.md) with any copy that includes
  those assets, preserve the recorded credits, and do not claim ownership or
  relicense material you did not create. Some provenance items in
  `ATTRIBUTION.md` are still flagged unverified; do not present them as
  cleared for commercial use.
- **Evidence and reports** such as `astra003` and other screening outputs are
  illustrative research artifacts, not measurements, flight data or proof of
  feasibility. Their provenance and redistribution status is recorded in
  [ATTRIBUTION.md](ATTRIBUTION.md).
- Do not use the ATLAS name or marks in a way that suggests your mod is an
  official ATLAS release or endorsed by the project.

## Before you publish

1. Run `node tools/atlas-mod.cjs test your-mod.json` (and/or pytest/Node tests
   if you include tests).
2. Confirm your README, `LICENSE`, `ATTRIBUTION.md` and `MODDING.md` travel
   with the copy.
3. Check that no excluded scratch path is present:
   `CLAUDE_*`, `mission003`, `.git`, `.venv`, `__pycache__`, `.pytest_cache`,
   `node_modules`, checkpoints, preview screenshots, local databases or
   credentials.
4. State clearly that results are estimates for exploration, not flight
   planning, and credit upstream data and textures as required.

Thank you for building on ATLAS. Thoughtful, well-documented community mods
and packs are welcome.
