# Atlas portable workers (offline SQLite queue)

`atlas/workers.py` is a local, single-process queue orchestrator for portable
**CPU** workers. It has no networking, no service discovery, no machine
registration, no shell execution, no daemons and no plugin loading. All work
travels as ordinary JSON files moved by an operator (USB stick, scp by the
operator, etc.).

```
operator                     worker (remote, air-gapped ok)
--------                     ------------------------------
submit job  ->  SQLite queue
claim       ->  signed assignment.json  ---(transfer)--->  worker runs
                                                            allowlisted task
result      <-  signed result.json      <--(transfer)-----  worker signs
verify signature + local deterministic replay
accept into checkpoint / accounting
```

## Trust model and safety properties

* **Explicit enrollment only.** `Store.enroll(worker_id, secret, proof=...)`
  requires an HMAC enrollment proof derived from a high-entropy secret that was
  delivered out of band. Knowing a worker id is not enough. Sealing is checked
  with `hmac.compare_digest`.
* **Authenticated protocol.** The orchestrator HMAC-SHA256 signs every
  assignment with the worker's secret; the worker signs every result. Payloads
  are canonical JSON (`sort_keys`, no NaN). Tampering anywhere invalidates the
  signature. Nonces and worker/job ids are bound to the assignment and compared
  in constant time.
* **Single allowlisted task.** Only `atlas.workflow.run(settings,
  checkpoint=None, steps=1)` may run. The task name is checked against
  `ALLOWED_TASKS`; no module path, expression, shell command or plugin file is
  ever executed. `register_task()` exists for in-process embedding/tests only.
* **CPU only, reservations with expiring leases.** Each assignment reserves
  exactly one CPU. Capacity is set with `set_capacity(n)`; leases have a TTL
  (`claim(..., ttl=300)`). Expired leases reclaim their reservation and return
  the job to the queue. **GPU use is disabled structurally** (`gpu_enabled` is
  always `False`, assignments carry `"gpu": false`, and GPU-ish settings are
  rejected).
* **Validated checkpoints.** Checkpoints must be JSON objects, depth ≤ 32,
  ≤ 256 KiB, finite numbers, string keys. A validated, detached copy is
  persisted between assignments, so a retry resumes from the last accepted
  checkpoint.
* **Idempotent job ids.** `job_id = "job_" + sha256(canonical(task, settings,
  checkpoint, steps))[:24]`. Submitting the same spec again returns the same
  job and creates no second unit of work.
* **No duplicate work/accounting.** Re-claiming while an assignment is open
  returns the *same* signed assignment. Accepting the same result again returns
  `{"status": "duplicate"}` and a unique ledger index guarantees one charge per
  assignment. Output digests are recorded so a retry that reproduces identical
  output is treated as a duplicate, not a new charge.
* **Replay before acceptance.** Every result is replayed locally with the same
  task, settings, checkpoint snapshot and steps. A digest of
  `{checkpoint, done, result?}` must match the worker output exactly, otherwise
  the result is rejected (`replay mismatch`) and the job is requeued.
* **Forged/stale rejection.** Unknown/expired/revoked assignments, wrong
  nonces, wrong worker/job ids, bad signatures, already-accepted assignments
  with different output, and results arriving after lease expiry are rejected
  without changing checkpoints or accounting.
* **Revocation.** `revoke(worker_id)` marks the worker revoked, closes its open
  assignments, releases its leases and requeues their jobs. Revocation creates
  **no ledger charges**, and later results from a revoked worker are rejected.
* **No external effects.** No HTTP/sockets, no subprocess, no GPU, no
  installs. Worker replay runs in-process. Run workers/orchestrator with
  `nice -n 19` and `OMP_NUM_THREADS=1` for low-priority single-thread CPU use.

The SQLite file is trusted local state and stores enrolled secrets (needed to
verify results later); it is created with mode `0600`. Keep it on the
orchestrator host only.

## Python SDK

```python
from atlas import workers

store = workers.Store("workers.sqlite")            # optional now=/registry=
store.set_capacity(4)

secret = open("w1.secret").read().strip()          # out-of-band material
store.enroll("w1", secret,
             proof=workers.enrollment_proof("w1", secret))

job_id = store.submit({"epochs": 4}, checkpoint=None, steps=1)

assignment = store.claim("w1", ttl=300)            # signed dict -> JSON file
result = workers.process_assignment(assignment, secret,
                                    expected_worker_id="w1")
outcome = store.accept_result(result)              # verify + replay + account
print(outcome)                                     # accepted / duplicate / rejected
print(store.status(), store.accounting())
store.revoke("w1")
```

`Store(..., registry={"atlas.workflow.run": fn})` injects a deterministic
implementation for embedding/tests. Otherwise `atlas.workflow.run` is imported
lazily; if it is not present, results are rejected as
`replay unavailable` (nothing is charged).

### Task contract

```python
def run(settings, checkpoint=None, steps=1) -> dict:
    return {"job_id": str, "checkpoint": dict | None, "done": bool}
```

`steps` must be `1..1_000_000`. The task must be deterministic; the orchestrator
re-runs it before accepting any result.

## CLI (operator workflow)

```bash
# Orchestrator host
.venv/bin/python -m atlas.workers --db queue.sqlite init --cpus 2
.venv/bin/python -m atlas.workers --db queue.sqlite enroll \
    --request w1-enroll.json
.venv/bin/python -m atlas.workers --db queue.sqlite submit --request job.json
.venv/bin/python -m atlas.workers --db queue.sqlite claim \
    --worker-id w1 --ttl 300 --out assignment.json
# -> carry assignment.json to the worker
# <- carry back result.json
.venv/bin/python -m atlas.workers --db queue.sqlite result --file result.json
.venv/bin/python -m atlas.workers --db queue.sqlite status
.venv/bin/python -m atlas.workers --db queue.sqlite jobs
.venv/bin/python -m atlas.workers --db queue.sqlite revoke --worker-id w1
```

On the worker host (secret from a file, never argv):

```bash
.venv/bin/python -m atlas.workers --db unused.sqlite worker \
    --assignment assignment.json --out result.json \
    --secret-file w1.secret --worker-id w1
```

Worker-side enrollment hand-off (secret goes into the operator-carried file):

```bash
.venv/bin/python -m atlas.workers --db queue.sqlite enroll-request \
    --worker-id w1 --secret-file w1.secret --out w1-enroll.json
```

`job.json` is `{"settings": {...}, "checkpoint": null, "steps": 1}`.
Protocol errors exit with status 2 and a JSON error on stderr.

## Persisted schema (SQLite)

| table | purpose |
| --- | --- |
| `meta` | schema version, CPU capacity, `gpu_enabled=0` |
| `workers` | worker id, secret digest material, status, enrollment/revoke time |
| `leases` | CPU reservations with `expires_at` and status |
| `jobs` | idempotent job spec, validated checkpoint, status, attempts, output |
| `assignments` | signed assignment snapshots, nonce, expiry, signature, result digest |
| `ledger` | accepted work units, one row per accepted assignment |

## Tests

```bash
OMP_NUM_THREADS=1 nice -n 19 .venv/bin/python -m unittest \
    discover -s tests -p 'test_workers.py' -v
```

The suite uses a mocked deterministic workflow, exercises enrollment,
allowlisting, GPU rejection, capacity, lease expiry, checkpoint resume,
idempotent job ids, duplicate acceptance/accounting, forged signatures, nonce
mismatch, replay divergence, stale results, revocation and the CLI round trip.
