# ATLAS community acceptance kit

This kit is for a small, consent-based, offline usability check of the local
Solar demo. It is not a publication campaign, an advertisement, a paid
promotion, or a claim of scientific validation. Do not buy ads or call people
to advertise the project.

## Consent before participation

Read this aloud or show it before starting. Record only that consent was given,
never a name or contact detail.

> This is a voluntary five-minute test of a local ATLAS Solar demo. I will ask
> you to run an offline Earth–Moon planning example, scrub the transit, and
> export a bundle. I will record only anonymized counts, such as whether you
> completed the task and whether you reopened the page or export. I will not
> record your name, voice, image, exact location, employer, account, or contact
> details. You may skip any step, stop at any time, and ask for your session to
> be deleted. The demo is an estimate for exploration, not flight planning. Do
> not enter personal, confidential, or regulated data.

Consent choices: `consented`, `declined`, `withdrew`. Declined and withdrawn
sessions are not counted as testers. Do not start the timer until consent is
recorded.

## Five-minute lunar test

Facilitator setup: use a clean checkout or extracted source archive, a supported
browser, and loopback only. Keep the network disconnected. No GPU is required.
Do not collect screen recordings, emails, or account identifiers.

1. **Open (30 s).** Start the local server and open `/solar` at
   `http://127.0.0.1:8137/solar`. Confirm the page loads with no remote requests.
2. **Choose (45 s).** Select the Moon and open **Earth–Moon logistics**.
3. **Load example (45 s).** Back up any existing plan first, then load the
   400 km example. Confirm the digest/integrity notice is visible.
4. **Compare (90 s).** Compare the same cargo across Human, Robot, and Probe
   profiles. Note which fields are editable and which are estimates.
5. **Scrub and inspect (60 s).** Scrub the estimated transit. State one thing
   the animation illustrates and one thing it does not model.
6. **Export and reopen (90 s).** Export a verified bundle, then reopen it (or
   reopen the app) and confirm it still loads. Report only success/failure.

Stop at five minutes. Ask the participant to delete any local export if they do
not want to keep it.

## Anonymized record

Store one row per consenting session with aggregate/session labels only:

| Field | Allowed values |
| --- | --- |
| `session_id` | random local code, not derived from a person |
| `consent` | `consented`, `declined`, `withdrew` |
| `completed` | `yes`, `no`, `stopped` |
| `reopened` | `yes`, `no` |
| `forked_kit` | `yes`, `no` |
| `blocking_issue` | short category, no personal detail |
| `notes` | task observation only; no names, contacts, or free-form personal data |

Do not record IP addresses, precise timestamps tied to a person, demographics,
employers, or account names. Aggregate counts before sharing.

## Acceptance criteria

The kit passes only when all of these anonymized thresholds are met:

- **20 testers** recruited with recorded consent.
- **16 complete** the five-minute task through export.
- **10 reopen** the app or exported bundle and confirm it still loads.
- **3 forks** create an independent local copy or fork of the kit without core
  team intervention.
- **One outside mod** — at least one independent moderator from outside the core
  team audits the counts, consent handling, and exclusions.

A failure is not fixed by recruiting more people silently. Report the aggregate
counts and blockers, keep consent records minimal, and repeat only with a
reviewed change. Publication, advertising, paid promotion, and calls to action
are explicitly out of scope for this kit.

## Safety and privacy rules

- Participation is voluntary; consent is required before any count is recorded.
- Report anonymized aggregate counts and short issue categories only.
- Never collect credentials, `.env` files, user SQLite databases, caches,
  checkpoints, or other people's data.
- Never publish the demo or community results as an advertisement. No ad calls.
- A moderator may stop the test for discomfort, confusion, or a privacy concern.
