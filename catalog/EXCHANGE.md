# X1 - Local Versioned Data Pack Catalog

`atlas.exchange` is a local-only, data-only pack catalog and curator CLI.
No git or network writes, no filesystem paths and no code evaluation are ever
performed from pack data. Executable, script, native and network permissions
are **denied unconditionally** until an isolation sandbox exists.

## Manifest (schema `x1.exchange.manifest/1`)

| field | meaning |
| --- | --- |
| `id`, `version` | pack name, SemVer (`MAJOR.MINOR.PATCH`); versions are immutable |
| `kind` | `crew` or `components` |
| `api_compatibility` | caret constrant, e.g. `^1.0.0` |
| `units` | `{name: {unit, support, daily}}` mass table |
| `license`, `attribution`, `provenance` | required strings |
| `dependencies` | `[{id, constraint}]`, resolved with cycle/missing checks |
| `permissions` | booleans; `executable/scripts/native/network` forced `false` |
| `test_fixture` | embedded `{crew, days, expected}` results |
| `sha256` | digest over the canonical manifest body (verified on load) |

## Catalog data (`catalog/crew.json`)

Embedded JSON copies of the two example packs (`components-baseline@1.0.0`,
`crew-explorers@1.0.0`) so the catalog is reproducible without files.

## Example crew pack

`crew-explorers@1.0.0` mirrors `web/crew.json` profiles, depends on
`components-baseline ^1.0.0`, and ships a fixture:
6 Humans, 2 Robots, 4 Probes over 30 days.

Mass math (verified in tests `test_crew_fixture_math`):

```
Human 2 * (90 + 450) = 1080   Robot 1 * (180 + 35) = 215
dry_mass = 1295               daily = 2*4 + 1*0.1 = 8.1 -> 10d = 81
wet_mass = 1376
```

## Curator CLI

```
.venv/bin/python -m atlas.exchange list
.venv/bin/python -m atlas.exchange show crew-explorers 1.0.0
.venv/bin/python -m atlas.exchange test crew-explorers 1.0.0
.venv/bin/python -m atlas.exchange resolve crew-explorers 1.0.0
.venv/bin/python -m atlas.exchange review approve crew-explorers 1.0.0 curator
.venv/bin/python -m atlas.exchange lock explorers crew-explorers@1.0.0
.venv/bin/python -m atlas.exchange diff crew-explorers 1.0.0 1.1.0
.venv/bin/python -m atlas.exchange rollback crew-explorers 1.0.0 curator
```

## Workflow

1. Insert -> state `pending` (default; never auto-enabled).
2. `approve` (explicit, recorded) -> usable by scenario locks.
3. `quarantine` (requires reason) / `revoke` -> unusable.
4. `appeal` records intent only; it **does not** re-enable a pack.
5. `ScenarioLock` pins `{id: {version, sha256}}`; `verify()` fails on missing
   or altered packs and `recover(snapshot)` restores only digest-matching copies.

## SDK example

```python
from atlas import exchange as x

store = x.default_store()
store.approve("crew-explorers", "1.0.0", "curator")
m = store.get("crew-explorers", "1.0.0")
print(x.run_fixture(m)["wet_mass"])          # fixture verified
lock = x.ScenarioLock.build(store, "explorers", {"crew-explorers": "1.0.0"})
print(lock.verify())                          # digests intact
print(store.diff("crew-explorers", "1.0.0", "1.0.0")["changed"])  # False
```

## Tests

```
.venv/bin/python -m pytest tests/test_exchange.py -q
```
