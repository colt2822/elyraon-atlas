# ATLAS build audit and Mission 003 pilot

**Decision — keep capture unestablished.** A simulated flyby is reproducible. Some retuned paths have negative orbital energy under ideal assumptions. The tested material, guidance and stow models provide no qualified route to capture.

DeepSeek implemented the changes and fixes. Codex inspected the calculations and ran the checks. This pilot shares trajectory code with the evidence library. Reusing that code limits independence. Claude's separate, excluded study (`atlas/evidence/mission003` in the working checkout) and its preregistration have their own scope. The records below belong to [astra003](atlas/evidence/astra003/).

## What changed in the app

Solar now supports a lunar example, crew comparisons, a schematic transit and portable scenarios with parent hashes. The SDK builds a crew mod into a scenario. The offline export serves Solar from a loopback static server. The model connector defaults to offline and offers a loopback endpoint and an opt-in DeepSeek adapter. Provider testing used mocks and offline paths. The budget counts attempts in one process and resets on restart. Cancellation works before dispatch. Actual model quality, billing and in-flight cancellation were outside these tests.

Mission 13 now reports a flyby at 1,303.607 km/s on the frozen catalog. Keeping the displayed entry parameters and selecting Akeson 2021 yields about 920.223 km/s. In that comparison both initial separation and offset use the selected star's radius. A change of reference radius changes the physical entry geometry. The old solver remains accessible for historical reproduction. The live app uses one stationary star and ideal instantaneous stow.

## Six research phases

1. **Broadband sail screen.** [Optical results](atlas/evidence/astra003/optics.json) cover eight modeled stacks and three separate hypothetical bounds. The single-sheet proxy supplies about 1.13% of nominal normal force per total mass. Its 843 K equilibrium estimate uses two ideal emitting faces. Actual emissivity can change this substantially. Transparent lossless approximations give zero modeled absorption and cannot establish a safe material temperature. [Atwater et al.](https://iliclab.org/assets/papers/2018_natmater_starshot.pdf) and [Ilic et al.](https://iliclab.org/assets/papers/2018_nanolett_heterostructures.pdf) address laser propulsion. Their designs require separate testing under broadband starlight.
2. **Trajectory sensitivity.** [System cases](atlas/evidence/astra003/reports/system.json) separate a distance-only change from retuning with [Akeson et al.](https://arxiv.org/abs/2104.10086) inputs. Under the pilot's fixed reference length the two retunes yield 98.166 and 100.118 years for 5.01 and 5.20 stellar radii. Starting illumination at 5,000 radii with the same asymptotic angular momentum changes the closer case to a 476 km/s flyby. Retuning again gives a simulated bound state. The two illustrative companion orientations shift the closer case's energy by about +16% and −24% of its initial binding magnitude. Those orientations do not predict an encounter epoch.
3. **Guidance.** [Trial counts and Wilson intervals](atlas/evidence/astra003/reports/guidance.json) use two visible seeds, 24 trials per radius, mode and seed, with common draws across modes. At 5.01 radii each mode succeeded 0 times out of 48. At 5.20 radii the open-loop policy passed 6 of 48 and the noisy and noise-free policies each passed 2 of 48. Success requires negative energy, heat within the assumed limit and clearance under ideal residual shutdown. No group met the 95% lower-confidence gate. With 24 trials per group even perfect results would fall short of that gate. One sensor-based command at entry tests a limited policy. Continuous guidance and genuinely blind validation remain open.
4. **Stow.** [Mechanism results](atlas/evidence/astra003/reports/mechanisms.json) track 20 nominal periods and count revolutions. Both ideal dark controls completed 20 revolutions. All ten finite-mechanism cases crossed inside five radii. At 5.20 radii the furling and switching examples lasted 5.41 and 7.68 nominal periods. A three-period screen would have missed these failures. The assumed residual coupling, timing and drift are illustrative. None is a hardware measurement.
5. **Alternative braking.** [Engineering bounds](atlas/evidence/astra003/reports/gaps.json) compare arrival-only propulsion and ideal reflection of interstellar protons. At a 100-year target, an ideal exhaust speed of 0.03 c requires a mass ratio of about 4.26 for the arrival burn alone. Slowing by 99% over 0.1 ly at the assumed 0.1 protons/cm³ needs about 14.6 million m² of effective interaction area per kg under perfect reflection. That estimate gives neither a realizable magnetic or electric field nor an insertion trajectory. Staged and hybrid propulsion still require coupled simulations.
6. **Technology gaps.** The optimistic fixed-distance screen scales required force per mass with inverse time squared, relative to the ideal 98.166-year case. It requires a 1 g payload over 100,000 m² and adopts a hypothetical 450 K threshold. No stack or hypothetical bound cleared both thermal and force requirements at any target. That finding applies only to this catalog and these assumptions.

| Target years | Minimum cruise speed at 4.344 ly | Ideal kinetic energy per kg | Maximum total loading at nominal optical efficiency |
|---:|---:|---:|---:|
| 100 | 4.344% c | 84.92 TJ | 0.892 mg/m² |
| 150 | 2.896% c | 37.71 TJ | 2.008 mg/m² |
| 250 | 1.738% c | 13.57 TJ | 5.578 mg/m² |
| 500 | 0.869% c | 3.39 TJ | 22.311 mg/m² |

## Audit and replay

Local retest passed 117 Python tests including slow cases, 19 Node tests and five Chromium scripts. The standalone Solar browser check blocked remote requests and exercised the example, comparison and bundle round trip. After a wording correction to the noise-free comparator, a fresh run reproduced all 288 trial rows byte for byte. The wording change produced a new configuration hash.

The audit found an importer scope error, a sign error that produced optical gain, incorrect optical field access, double-counted payload, a missed thermal peak and an angular drift unit mismatch. Corrected tests exercise each affected calculation or workflow. A companion-light computation initially returned errors inside valid JSON. The corrected run includes six successful companion integrations. The test for the steering corner now uses a trajectory that actually reaches it.

Run from the repository root with the project environment. Keep numeric libraries at one thread and use low CPU priority. The optics module writes its own JSON. The other four modules print JSON. Guidance resumes a matching checkpoint. To obtain independent trial regeneration, run in a separate copy with no pilot checkpoint. The mechanism run includes elapsed wall time, which varies across runs.

| Check | Command |
|---|---|
| Pilot | Run `.venv/bin/python -m atlas.evidence.astra003.optics` followed by the same command with `system`, `guidance`, `mechanisms` and `gaps` in turn |
| Python including slow cases | `ATLAS_EVIDENCE_SLOW=1 .venv/bin/python -m unittest discover -s tests` |
| Scenario, routes and SDK | `node --test tests/*.test.js` |
| Browser | Set `CHROME` to the headless Chromium executable. Run each of `tests/browser.py`, `tests/solar_browser.py`, `tests/network_browser.py`, `tests/workbench_browser.py` and `tests/solar_bundle_browser.py` with the project Python and Playwright |

These are local checks. Product work beyond this pilot remains outside the release archive. Release licensing, a clean installation from a tagged checkout, independent reproduction, outside usability tests and publication remain open. See [ATTRIBUTION.md](ATTRIBUTION.md) for the provenance and rights decisions still required.
