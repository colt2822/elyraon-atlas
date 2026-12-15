"""Local SQLite queue orchestrator for portable remote CPU workers.

Work is exchanged *only* as JSON files carried by an operator between this
orchestrator and a worker.  There is no networking, no service discovery, no
machine registration, no shell execution and no plugin loading.

Trust model
-----------
* A worker must be explicitly enrolled by the operator with a high-entropy
  shared secret delivered out of band.  Enrollment itself carries an HMAC
  proof, so merely knowing a worker id is not enough.
* Every assignment sent to a worker is HMAC-signed by the orchestrator with
  that worker's secret; every returned result is HMAC-signed by the worker.
* Only one task is allowlisted: ``atlas.workflow.run(settings, checkpoint=None,
  steps=1)``.  It must return ``{"job_id": str, "checkpoint": ..., "done": bool}``.
* Before a result is accepted, the orchestrator replays the task locally and
  compares a digest of the output.  Forged, divergent, stale and replayed
  results are rejected.
* CPU reservations use short-lived leases.  Expired leases return the job to
  the queue.  GPU use is disabled and cannot be enabled through the API.
* Accounting (charged work units) happens once per accepted assignment.  A
  duplicate acceptance is idempotent and never charged twice.  Revoking a
  worker produces no charges.

The database is a trusted local artifact; it holds the enrolled worker
secrets so signatures can be verified at result time.  The file is created
with mode 0600.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import importlib
import json
import math
import os
import re
import secrets as _secrets
import sqlite3
import sys
import time
from contextlib import contextmanager

# ---------------------------------------------------------------------------
# Constants / errors
# ---------------------------------------------------------------------------

TASK = "atlas.workflow.run"
ALLOWED_TASKS = frozenset({TASK})
ASSIGNMENT_KIND = "atlas.assignment.v1"
RESULT_KIND = "atlas.result.v1"
SCHEMA_VERSION = "1"

MAX_CHECKPOINT_BYTES = 256 * 1024
MAX_SETTINGS_BYTES = 64 * 1024
MAX_DEPTH = 32
MAX_STEPS = 1_000_000
DEFAULT_TTL = 300.0
MIN_SECRET_CHARS = 16
WORKER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

_TASK_REGISTRY: dict[str, object] = {}


class WorkerError(Exception):
    """Base class for orchestrator/protocol errors."""


class ValidationError(WorkerError):
    """Malformed or unsafe input."""


class EnrollmentError(WorkerError):
    """Enrollment or worker state problem."""


class CapacityError(WorkerError):
    """Not enough reserved CPU capacity."""


class SignatureError(WorkerError):
    """Missing or invalid HMAC signature."""


class StaleError(WorkerError):
    """Assignment/result is stale or already closed."""


class ReplayError(WorkerError):
    """Local deterministic replay failed or diverged."""


# ---------------------------------------------------------------------------
# Canonical JSON and validation
# ---------------------------------------------------------------------------


def canonical(value) -> bytes:
    """Deterministic JSON encoding used for hashing and signatures."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _check_json(value, what: str, depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        raise ValidationError(f"{what}: nesting deeper than {MAX_DEPTH}")
    if value is None or isinstance(value, (bool, int, str)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValidationError(f"{what}: non-finite float")
        return
    if isinstance(value, list):
        for item in value:
            _check_json(item, what, depth + 1)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or not key:
                raise ValidationError(f"{what}: object keys must be non-empty strings")
            _check_json(item, what, depth + 1)
        return
    raise ValidationError(f"{what}: unsupported type {type(value).__name__}")


def validate_checkpoint(checkpoint):
    """Validate a checkpoint and return a detached JSON copy (or ``None``)."""
    if checkpoint is None:
        return None
    if not isinstance(checkpoint, dict):
        raise ValidationError("checkpoint must be a JSON object or null")
    _check_json(checkpoint, "checkpoint")
    blob = canonical(checkpoint)
    if len(blob) > MAX_CHECKPOINT_BYTES:
        raise ValidationError("checkpoint too large")
    return json.loads(blob)


def _reject_gpu(value, path: str = "settings") -> None:
    """Recursively reject any request to use a GPU/accelerator."""
    if isinstance(value, dict):
        for key, item in value.items():
            lkey = key.lower()
            if ("gpu" in lkey or "cuda" in lkey) and item not in (None, False, 0, ""):
                raise ValidationError(f"{path}.{key}: GPU use is disabled")
            if lkey in ("device", "devices", "backend", "accelerator"):
                items = item if isinstance(item, list) else [item]
                for entry in items:
                    if isinstance(entry, str) and entry.lower().startswith(
                        ("cuda", "gpu", "mps", "rocm")
                    ):
                        raise ValidationError(f"{path}.{key}: GPU use is disabled")
            _reject_gpu(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_gpu(item, f"{path}[{index}]")


def validate_settings(settings):
    if settings is None:
        settings = {}
    if not isinstance(settings, dict):
        raise ValidationError("settings must be a JSON object")
    _check_json(settings, "settings")
    blob = canonical(settings)
    if len(blob) > MAX_SETTINGS_BYTES:
        raise ValidationError("settings too large")
    _reject_gpu(settings)
    return json.loads(blob)


def _validate_steps(steps) -> int:
    if isinstance(steps, bool) or not isinstance(steps, int):
        raise ValidationError("steps must be an integer")
    if steps < 1 or steps > MAX_STEPS:
        raise ValidationError(f"steps must be between 1 and {MAX_STEPS}")
    return steps


def _validate_worker_id(worker_id: str) -> str:
    if not isinstance(worker_id, str) or not WORKER_ID_RE.match(worker_id):
        raise ValidationError(
            "worker_id must be 1-64 chars of [A-Za-z0-9_.-] starting alphanumeric"
        )
    return worker_id


def _validate_cpus(cpus) -> int:
    if isinstance(cpus, bool) or not isinstance(cpus, int) or not 1 <= cpus <= 64:
        raise ValidationError("cpus must be an integer between 1 and 64")
    return cpus


def _secret_bytes(secret) -> bytes:
    if isinstance(secret, str):
        secret = secret.encode("utf-8")
    if not isinstance(secret, (bytes, bytearray)):
        raise ValidationError("secret must be text or bytes")
    secret = bytes(secret)
    if len(secret) < MIN_SECRET_CHARS:
        raise ValidationError("worker secret is too short")
    if len(secret) > 4096:
        raise ValidationError("worker secret is too long")
    return secret


def _validate_task(task: str) -> str:
    if task not in ALLOWED_TASKS:
        raise ValidationError(f"task not allowlisted: {task!r}")
    return task


# ---------------------------------------------------------------------------
# Task resolution (allowlisted only)
# ---------------------------------------------------------------------------


def register_task(name: str, fn, *, replace: bool = False) -> None:
    """Register an in-process implementation for an allowlisted task.

    This is for embedding/tests only; nothing is loaded from files or plugins.
    """
    _validate_task(name)
    if not callable(fn):
        raise ValidationError("task implementation must be callable")
    if name in _TASK_REGISTRY and not replace:
        raise ValidationError(f"task already registered: {name}")
    _TASK_REGISTRY[name] = fn


def unregister_task(name: str) -> None:
    _TASK_REGISTRY.pop(name, None)


def resolve_task(name: str, registry=None):
    """Resolve an allowlisted task to a callable (never arbitrary imports)."""
    _validate_task(name)
    if registry is not None and name in registry:
        fn = registry[name]
    elif name in _TASK_REGISTRY:
        fn = _TASK_REGISTRY[name]
    else:
        module_name, _, attr = name.rpartition(".")
        if not module_name:
            raise ValidationError(f"invalid task name: {name!r}")
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:  # pragma: no cover - environment dependent
            raise ReplayError(f"task module unavailable: {module_name}") from exc
        fn = getattr(module, attr, None)
    if not callable(fn):
        raise ReplayError(f"task is not callable: {name}")
    return fn


def _run_task(name, settings, checkpoint, steps, registry=None):
    fn = resolve_task(name, registry)
    out = fn(settings, checkpoint=checkpoint, steps=steps)
    if not isinstance(out, dict):
        raise ReplayError("task must return a JSON object")
    if not isinstance(out.get("job_id"), str) or not out["job_id"]:
        raise ReplayError("task output must contain a non-empty job_id")
    if not isinstance(out.get("done"), bool):
        raise ReplayError("task output must contain a boolean done")
    checkpoint_out = validate_checkpoint(out.get("checkpoint"))
    result = {"job_id": out["job_id"], "checkpoint": checkpoint_out, "done": out["done"]}
    if "result" in out:
        _check_json(out["result"], "task result")
        result["result"] = out["result"]
    return result


def output_digest(output: dict) -> str:
    """Digest of the semantically comparable parts of a task output."""
    payload = {"checkpoint": output.get("checkpoint"), "done": output.get("done")}
    if "result" in output:
        payload["result"] = output["result"]
    return hashlib.sha256(canonical(payload)).hexdigest()


# ---------------------------------------------------------------------------
# Signatures
# ---------------------------------------------------------------------------


def sign_payload(payload: dict, secret) -> str:
    body = canonical({k: v for k, v in payload.items() if k != "signature"})
    return hmac.new(_secret_bytes(secret), body, hashlib.sha256).hexdigest()


def verify_payload(payload: dict, secret) -> None:
    signature = payload.get("signature")
    if not isinstance(signature, str) or len(signature) != 64:
        raise SignatureError("missing or malformed signature")
    expected = sign_payload(payload, secret)
    if not hmac.compare_digest(expected, signature):
        raise SignatureError("signature mismatch")


def enrollment_proof(worker_id: str, secret) -> str:
    key = _secret_bytes(secret)
    message = b"atlas.enroll.v1:" + _validate_worker_id(worker_id).encode("ascii")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def enroll_request(worker_id: str, secret, *, cpus: int = 1) -> dict:
    """Build the JSON enrollment hand-off a worker gives the operator."""
    return {
        "kind": "atlas.enroll.v1",
        "worker_id": _validate_worker_id(worker_id),
        "cpus": _validate_cpus(cpus),
        "secret": _secret_bytes(secret).decode("utf-8", "surrogateescape"),
        "proof": enrollment_proof(worker_id, secret),
    }


# ---------------------------------------------------------------------------
# SQLite store
# ---------------------------------------------------------------------------


_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workers (
    worker_id TEXT PRIMARY KEY,
    secret_hex TEXT NOT NULL,
    cpus INTEGER NOT NULL,
    status TEXT NOT NULL,
    enrolled_at REAL NOT NULL,
    revoked_at REAL
);
CREATE TABLE IF NOT EXISTS leases (
    lease_id TEXT PRIMARY KEY,
    worker_id TEXT NOT NULL,
    cpus INTEGER NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    spec_hash TEXT NOT NULL,
    task TEXT NOT NULL,
    settings_json TEXT NOT NULL,
    checkpoint_json TEXT NOT NULL,
    steps INTEGER NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    accepted_digest TEXT,
    output_json TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS assignments (
    assignment_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    worker_id TEXT NOT NULL,
    lease_id TEXT NOT NULL,
    task TEXT NOT NULL,
    settings_json TEXT NOT NULL,
    checkpoint_json TEXT NOT NULL,
    steps INTEGER NOT NULL,
    cpus INTEGER NOT NULL,
    nonce TEXT NOT NULL,
    issued_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    status TEXT NOT NULL,
    signature TEXT NOT NULL,
    result_digest TEXT,
    output_json TEXT,
    reason TEXT
);
CREATE TABLE IF NOT EXISTS ledger (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    worker_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    assignment_id TEXT NOT NULL,
    units INTEGER NOT NULL,
    kind TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ledger_accepted_unique
    ON ledger(assignment_id) WHERE kind = 'accepted';
CREATE INDEX IF NOT EXISTS jobs_status_idx ON jobs(status, created_at);
CREATE INDEX IF NOT EXISTS assignments_worker_idx ON assignments(worker_id, status);
CREATE INDEX IF NOT EXISTS leases_status_idx ON leases(status, expires_at);
"""


class Store:
    """Local orchestrator state.  One process/connection per store."""

    def __init__(self, path="workers.sqlite", *, now=None, registry=None):
        self.path = os.fspath(path)
        self._now = now or time.time
        self.registry = registry
        self.con = sqlite3.connect(self.path, timeout=30.0, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA foreign_keys=ON")
        self._migrate()
        self._restrict_permissions()

    # -- infrastructure ----------------------------------------------------
    def _restrict_permissions(self):
        try:
            os.chmod(self.path, 0o600)
        except OSError:  # pragma: no cover - platform dependent
            pass

    def _migrate(self):
        # executescript() issues an implicit COMMIT, so keep it outside _tx().
        self.con.executescript(_SCHEMA)
        with self._tx() as con:
            con.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', ?)",
                (SCHEMA_VERSION,),
            )
            con.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('cpu_capacity', '0')"
            )
            con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('gpu_enabled', '0')")

    @contextmanager
    def _tx(self):
        self.con.execute("BEGIN IMMEDIATE")
        try:
            yield self.con
        except BaseException:
            self.con.execute("ROLLBACK")
            raise
        else:
            self.con.execute("COMMIT")

    def now(self) -> float:
        return float(self._now())

    def close(self):
        self.con.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _meta(self, key: str, default: str = "") -> str:
        row = self.con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def _set_meta(self, con, key: str, value: str):
        con.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    # -- capacity / GPU ----------------------------------------------------
    @property
    def gpu_enabled(self) -> bool:
        return False  # structurally disabled; no setter on purpose

    def set_capacity(self, cpus: int) -> int:
        if isinstance(cpus, bool) or not isinstance(cpus, int) or cpus < 0:
            raise ValidationError("capacity must be a non-negative integer")
        with self._tx() as con:
            self._set_meta(con, "cpu_capacity", str(cpus))
        return cpus

    def capacity(self) -> int:
        return int(self._meta("cpu_capacity", "0"))

    def _reserved_cpus(self) -> int:
        row = self.con.execute(
            "SELECT COALESCE(SUM(cpus), 0) AS used FROM leases WHERE status='active'"
        ).fetchone()
        return int(row["used"])

    # -- enrollment / revocation ------------------------------------------
    def enroll(self, worker_id: str, secret, *, cpus: int = 1, proof=None) -> dict:
        worker_id = _validate_worker_id(worker_id)
        secret_bytes = _secret_bytes(secret)
        cpus = _validate_cpus(cpus)
        if proof is None:
            raise EnrollmentError("enrollment requires an out-of-band proof")
        expected = enrollment_proof(worker_id, secret_bytes)
        if not isinstance(proof, str) or not hmac.compare_digest(expected, proof):
            raise EnrollmentError("invalid enrollment proof")
        secret_hex = secret_bytes.hex()
        with self._tx() as con:
            existing = con.execute(
                "SELECT * FROM workers WHERE worker_id=?", (worker_id,)
            ).fetchone()
            if existing:
                if existing["status"] == "active" and hmac.compare_digest(
                    existing["secret_hex"], secret_hex
                ):
                    return {"worker_id": worker_id, "status": "active", "enrolled": False}
                raise EnrollmentError("worker already enrolled with different material")
            con.execute(
                "INSERT INTO workers(worker_id, secret_hex, cpus, status, enrolled_at) "
                "VALUES(?, ?, ?, 'active', ?)",
                (worker_id, secret_hex, cpus, self.now()),
            )
        return {"worker_id": worker_id, "status": "active", "enrolled": True}

    def _worker(self, worker_id: str):
        return self.con.execute(
            "SELECT * FROM workers WHERE worker_id=?", (worker_id,)
        ).fetchone()

    def _worker_secret(self, row) -> bytes:
        return bytes.fromhex(row["secret_hex"])

    def revoke(self, worker_id: str) -> dict:
        worker_id = _validate_worker_id(worker_id)
        now = self.now()
        with self._tx() as con:
            row = con.execute(
                "SELECT * FROM workers WHERE worker_id=?", (worker_id,)
            ).fetchone()
            if not row:
                raise EnrollmentError("unknown worker")
            if row["status"] == "revoked":
                return {"worker_id": worker_id, "status": "revoked", "assignments": 0}
            con.execute(
                "UPDATE workers SET status='revoked', revoked_at=? WHERE worker_id=?",
                (now, worker_id),
            )
            open_rows = con.execute(
                "SELECT assignment_id, job_id FROM assignments "
                "WHERE worker_id=? AND status='open'",
                (worker_id,),
            ).fetchall()
            for assignment in open_rows:
                con.execute(
                    "UPDATE assignments SET status='revoked', reason='worker revoked' "
                    "WHERE assignment_id=?",
                    (assignment["assignment_id"],),
                )
                con.execute(
                    "UPDATE jobs SET status='queued', updated_at=? "
                    "WHERE job_id=? AND status='assigned'",
                    (now, assignment["job_id"]),
                )
            con.execute(
                "UPDATE leases SET status='revoked' WHERE worker_id=? AND status='active'",
                (worker_id,),
            )
        # Deliberately no ledger entries: revocation carries no charges.
        return {
            "worker_id": worker_id,
            "status": "revoked",
            "assignments": len(open_rows),
        }

    # -- jobs --------------------------------------------------------------
    @staticmethod
    def _job_id_for(task: str, settings: dict, checkpoint, steps: int) -> str:
        spec = {"task": task, "settings": settings, "checkpoint": checkpoint, "steps": steps}
        return "job_" + hashlib.sha256(canonical(spec)).hexdigest()[:24]

    def submit(self, settings=None, checkpoint=None, *, steps=1, task=TASK) -> str:
        """Idempotently enqueue a workflow step chain and return its job id."""
        task = _validate_task(task)
        settings = validate_settings(settings)
        checkpoint = validate_checkpoint(checkpoint)
        steps = _validate_steps(steps)
        job_id = self._job_id_for(task, settings, checkpoint, steps)
        now = self.now()
        with self._tx() as con:
            existing = con.execute(
                "SELECT job_id FROM jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if existing:
                return job_id  # identical spec: no duplicate job / work
            con.execute(
                "INSERT INTO jobs(job_id, spec_hash, task, settings_json, checkpoint_json, "
                "steps, status, attempts, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, 'queued', 0, ?, ?)",
                (
                    job_id,
                    job_id[len("job_"):],
                    task,
                    canonical(settings).decode("utf-8"),
                    canonical(checkpoint).decode("utf-8"),
                    steps,
                    now,
                    now,
                ),
            )
        return job_id

    def job(self, job_id: str) -> dict | None:
        row = self.con.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return dict(row) if row else None

    def jobs(self) -> list[dict]:
        return [
            dict(row)
            for row in self.con.execute(
                "SELECT job_id, task, status, attempts, steps, accepted_digest, "
                "created_at, updated_at FROM jobs ORDER BY created_at, job_id"
            )
        ]

    # -- leases / expiry ---------------------------------------------------
    def _expire(self, con, now: float) -> None:
        con.execute(
            "UPDATE leases SET status='expired' WHERE status='active' AND expires_at<=?",
            (now,),
        )
        expired = con.execute(
            "SELECT assignment_id, job_id FROM assignments "
            "WHERE status='open' AND expires_at<=?",
            (now,),
        ).fetchall()
        for row in expired:
            con.execute(
                "UPDATE assignments SET status='expired', reason='lease expired' "
                "WHERE assignment_id=?",
                (row["assignment_id"],),
            )
            con.execute(
                "UPDATE jobs SET status='queued', updated_at=? "
                "WHERE job_id=? AND status='assigned'",
                (now, row["job_id"]),
            )

    def expire(self) -> int:
        with self._tx() as con:
            now = self.now()
            before = con.execute(
                "SELECT COUNT(*) AS n FROM assignments WHERE status='open' AND expires_at<=?",
                (now,),
            ).fetchone()["n"]
            self._expire(con, now)
        return int(before)

    # -- assignments -------------------------------------------------------
    def _assignment_payload(self, row) -> dict:
        return {
            "kind": ASSIGNMENT_KIND,
            "protocol": 1,
            "assignment_id": row["assignment_id"],
            "job_id": row["job_id"],
            "worker_id": row["worker_id"],
            "task": row["task"],
            "settings": json.loads(row["settings_json"]),
            "checkpoint": json.loads(row["checkpoint_json"]),
            "steps": row["steps"],
            "cpus": row["cpus"],
            "gpu": False,
            "nonce": row["nonce"],
            "issued_at": row["issued_at"],
            "expires_at": row["expires_at"],
        }

    def _signed_assignment(self, row, secret) -> dict:
        payload = self._assignment_payload(row)
        payload["signature"] = sign_payload(payload, secret)
        return payload

    def claim(self, worker_id: str, *, ttl: float = DEFAULT_TTL) -> dict | None:
        """Reserve one CPU and hand the worker its next signed assignment.

        Returns ``None`` when there is no queued work or no capacity.  Repeated
        calls while an unexpired assignment is open return the same signed
        assignment (safe for interrupted operator transfers).
        """
        worker_id = _validate_worker_id(worker_id)
        if not isinstance(ttl, (int, float)) or isinstance(ttl, bool) or not ttl > 0:
            raise ValidationError("ttl must be a positive number of seconds")
        now = self.now()
        with self._tx() as con:
            self._expire(con, now)
            worker = con.execute(
                "SELECT * FROM workers WHERE worker_id=?", (worker_id,)
            ).fetchone()
            if not worker:
                raise EnrollmentError("unknown worker")
            if worker["status"] != "active":
                raise EnrollmentError("worker is revoked")
            open_row = con.execute(
                "SELECT * FROM assignments WHERE worker_id=? AND status='open' "
                "ORDER BY issued_at DESC LIMIT 1",
                (worker_id,),
            ).fetchone()
            if open_row:
                return self._signed_assignment(open_row, self._worker_secret(worker))
            if self._reserved_cpus() + 1 > self.capacity():
                return None
            job = con.execute(
                "SELECT * FROM jobs WHERE status='queued' ORDER BY created_at, job_id LIMIT 1"
            ).fetchone()
            if not job:
                return None
            lease_id = "lease_" + _secrets.token_hex(8)
            assignment_id = "asg_" + _secrets.token_hex(12)
            nonce = _secrets.token_hex(16)
            expires_at = now + float(ttl)
            con.execute(
                "INSERT INTO leases(lease_id, worker_id, cpus, created_at, expires_at, status) "
                "VALUES(?, ?, 1, ?, ?, 'active')",
                (lease_id, worker_id, now, expires_at),
            )
            con.execute(
                "UPDATE jobs SET status='assigned', attempts=attempts+1, updated_at=? "
                "WHERE job_id=?",
                (now, job["job_id"]),
            )
            con.execute(
                "INSERT INTO assignments(assignment_id, job_id, worker_id, lease_id, task, "
                "settings_json, checkpoint_json, steps, cpus, nonce, issued_at, expires_at, "
                "status, signature) VALUES(?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, 'open', '')",
                (
                    assignment_id,
                    job["job_id"],
                    worker_id,
                    lease_id,
                    job["task"],
                    job["settings_json"],
                    job["checkpoint_json"],
                    job["steps"],
                    nonce,
                    now,
                    expires_at,
                ),
            )
            row = con.execute(
                "SELECT * FROM assignments WHERE assignment_id=?", (assignment_id,)
            ).fetchone()
            payload = self._assignment_payload(row)
            signature = sign_payload(payload, self._worker_secret(worker))
            con.execute(
                "UPDATE assignments SET signature=? WHERE assignment_id=?",
                (signature, assignment_id),
            )
            payload["signature"] = signature
            return payload

    def assignment(self, assignment_id: str) -> dict | None:
        row = self.con.execute(
            "SELECT * FROM assignments WHERE assignment_id=?", (assignment_id,)
        ).fetchone()
        return dict(row) if row else None

    # -- result acceptance -------------------------------------------------
    def _inspect_result(self, result: dict) -> dict:
        if not isinstance(result, dict):
            raise ValidationError("result must be a JSON object")
        if result.get("kind") != RESULT_KIND:
            raise ValidationError("unexpected result kind")
        for field in ("assignment_id", "job_id", "worker_id", "nonce"):
            if not isinstance(result.get(field), str) or not result[field]:
                raise ValidationError(f"result is missing {field}")
        output = result.get("output")
        if not isinstance(output, dict):
            raise ValidationError("result.output must be an object")
        if not isinstance(output.get("job_id"), str) or not output["job_id"]:
            raise ValidationError("result.output.job_id is required")
        if not isinstance(output.get("done"), bool):
            raise ValidationError("result.output.done must be boolean")
        checkpoint = validate_checkpoint(output.get("checkpoint"))
        if "result" in output:
            _check_json(output["result"], "result.output.result")
        comparable = {"checkpoint": checkpoint, "done": output["done"]}
        if "result" in output:
            comparable["result"] = output["result"]
        digest = output_digest(comparable)
        worker = self._worker(result["worker_id"])
        if not worker:
            raise EnrollmentError("unknown worker")
        if worker["status"] != "active":
            raise EnrollmentError("worker is revoked")
        verify_payload(result, self._worker_secret(worker))
        row = self.con.execute(
            "SELECT * FROM assignments WHERE assignment_id=?",
            (result["assignment_id"],),
        ).fetchone()
        if not row:
            raise StaleError("unknown assignment")
        if not hmac.compare_digest(row["worker_id"], result["worker_id"]):
            raise StaleError("assignment/worker mismatch")
        if not hmac.compare_digest(row["job_id"], result["job_id"]):
            raise StaleError("assignment/job mismatch")
        if not hmac.compare_digest(row["nonce"], result["nonce"]):
            raise StaleError("nonce mismatch (stale or forged result)")
        if row["status"] == "accepted":
            if row["result_digest"] and hmac.compare_digest(row["result_digest"], digest):
                return {"status": "duplicate", "job_id": row["job_id"],
                        "assignment_id": row["assignment_id"]}
            raise StaleError("assignment already accepted with different output")
        if row["status"] != "open":
            raise StaleError(f"assignment is {row['status']}")
        if self.now() > float(row["expires_at"]):
            raise StaleError("assignment lease expired")
        return {
            "status": "open",
            "digest": digest,
            "assignment": dict(row),
            "output": {
                "job_id": output["job_id"],
                "checkpoint": checkpoint,
                "done": output["done"],
                **({"result": output["result"]} if "result" in output else {}),
            },
        }

    def accept_result(self, result: dict) -> dict:
        """Authenticate, replay-verify and account one worker result."""
        assignment_hint = result.get("assignment_id") if isinstance(result, dict) else None
        try:
            inspected = self._inspect_result(result)
        except SignatureError as exc:
            return {"status": "rejected", "reason": f"signature: {exc}",
                    "assignment_id": assignment_hint}
        except WorkerError as exc:
            if isinstance(exc, StaleError):
                # An expired lease must be reclaimed immediately so the job
                # becomes available for another worker.
                self.expire()
            return {"status": "rejected", "reason": str(exc),
                    "assignment_id": assignment_hint}
        if inspected["status"] == "duplicate":
            return inspected
        row = inspected["assignment"]
        try:
            expected = _run_task(
                row["task"],
                json.loads(row["settings_json"]),
                json.loads(row["checkpoint_json"]),
                row["steps"],
                self.registry,
            )
        except WorkerError as exc:
            return {"status": "rejected", "reason": f"replay unavailable: {exc}",
                    "assignment_id": row["assignment_id"], "job_id": row["job_id"]}
        except Exception as exc:  # noqa: BLE001 - untrusted task boundary
            return {"status": "rejected", "reason": f"replay failed: {exc}",
                    "assignment_id": row["assignment_id"], "job_id": row["job_id"]}
        expected_digest = output_digest(expected)
        now = self.now()
        with self._tx() as con:
            current = con.execute(
                "SELECT * FROM assignments WHERE assignment_id=?",
                (row["assignment_id"],),
            ).fetchone()
            if not current:
                return {"status": "rejected", "reason": "assignment vanished"}
            if current["status"] == "accepted":
                if current["result_digest"] and hmac.compare_digest(
                    current["result_digest"], inspected["digest"]
                ):
                    return {"status": "duplicate", "job_id": current["job_id"],
                            "assignment_id": current["assignment_id"]}
                return {"status": "rejected", "reason": "assignment already accepted",
                        "assignment_id": current["assignment_id"]}
            if current["status"] != "open":
                return {"status": "rejected",
                        "reason": f"assignment is {current['status']}",
                        "assignment_id": current["assignment_id"]}
            if now > float(current["expires_at"]):
                self._expire(con, now)
                return {"status": "rejected", "reason": "stale: lease expired",
                        "assignment_id": current["assignment_id"]}
            if not hmac.compare_digest(inspected["digest"], expected_digest):
                con.execute(
                    "UPDATE assignments SET status='rejected', result_digest=?, "
                    "reason='replay mismatch' WHERE assignment_id=?",
                    (inspected["digest"], current["assignment_id"]),
                )
                con.execute(
                    "UPDATE leases SET status='released' WHERE lease_id=?",
                    (current["lease_id"],),
                )
                con.execute(
                    "UPDATE jobs SET status='queued', updated_at=? "
                    "WHERE job_id=? AND status='assigned'",
                    (now, current["job_id"]),
                )
                return {"status": "rejected", "reason": "replay mismatch",
                        "assignment_id": current["assignment_id"],
                        "job_id": current["job_id"]}
            job = con.execute(
                "SELECT * FROM jobs WHERE job_id=?", (current["job_id"],)
            ).fetchone()
            if not job:
                return {"status": "rejected", "reason": "unknown job"}
            if job["status"] == "done":
                return {"status": "duplicate", "job_id": job["job_id"],
                        "assignment_id": current["assignment_id"]}
            output = inspected["output"]
            output_json = canonical(output).decode("utf-8")
            checkpoint_json = canonical(output["checkpoint"]).decode("utf-8")
            done = output["done"]
            con.execute(
                "UPDATE assignments SET status='accepted', result_digest=?, output_json=? "
                "WHERE assignment_id=?",
                (inspected["digest"], output_json, current["assignment_id"]),
            )
            con.execute(
                "UPDATE leases SET status='released' WHERE lease_id=?",
                (current["lease_id"],),
            )
            con.execute(
                "UPDATE jobs SET status=?, checkpoint_json=?, accepted_digest=?, "
                "output_json=?, updated_at=? WHERE job_id=?",
                ("done" if done else "queued", checkpoint_json, inspected["digest"],
                 output_json, now, current["job_id"]),
            )
            con.execute(
                "INSERT INTO ledger(worker_id, job_id, assignment_id, units, kind, created_at) "
                "VALUES(?, ?, ?, ?, 'accepted', ?)",
                (current["worker_id"], current["job_id"], current["assignment_id"],
                 current["steps"], now),
            )
        return {
            "status": "accepted",
            "job_id": current["job_id"],
            "assignment_id": current["assignment_id"],
            "units": current["steps"],
            "done": done,
        }

    # -- accounting / status ----------------------------------------------
    def accounting(self) -> list[dict]:
        return [
            dict(row)
            for row in self.con.execute(
                "SELECT worker_id, SUM(units) AS units, COUNT(*) AS entries "
                "FROM ledger WHERE kind='accepted' GROUP BY worker_id ORDER BY worker_id"
            )
        ]

    def status(self) -> dict:
        self.expire()
        workers = [
            dict(row)
            for row in self.con.execute(
                "SELECT worker_id, cpus, status, enrolled_at, revoked_at "
                "FROM workers ORDER BY worker_id"
            )
        ]
        counts = {
            row["status"]: row["n"]
            for row in self.con.execute(
                "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"
            )
        }
        assignments = {
            row["status"]: row["n"]
            for row in self.con.execute(
                "SELECT status, COUNT(*) AS n FROM assignments GROUP BY status"
            )
        }
        return {
            "capacity_cpus": self.capacity(),
            "reserved_cpus": self._reserved_cpus(),
            "gpu_enabled": self.gpu_enabled,
            "workers": workers,
            "jobs": counts,
            "assignments": assignments,
            "accounting": self.accounting(),
            "now": self.now(),
        }


# ---------------------------------------------------------------------------
# Worker-side SDK
# ---------------------------------------------------------------------------


def process_assignment(assignment: dict, secret, *, registry=None, now=None,
                       expected_worker_id: str | None = None) -> dict:
    """Verify a signed assignment, run the allowlisted task, sign the result."""
    clock = now or time.time
    current = float(clock())
    if not isinstance(assignment, dict):
        raise ValidationError("assignment must be a JSON object")
    if assignment.get("kind") != ASSIGNMENT_KIND:
        raise ValidationError("unexpected assignment kind")
    verify_payload(assignment, secret)
    if assignment.get("gpu") not in (False, None):
        raise ValidationError("GPU assignments are disabled")
    task = _validate_task(assignment.get("task"))
    worker_id = _validate_worker_id(assignment.get("worker_id"))
    if expected_worker_id is not None and worker_id != _validate_worker_id(expected_worker_id):
        raise ValidationError("assignment is for a different worker")
    if not isinstance(assignment.get("assignment_id"), str) or not isinstance(
        assignment.get("job_id"), str
    ):
        raise ValidationError("assignment ids are required")
    if not isinstance(assignment.get("nonce"), str) or not assignment["nonce"]:
        raise ValidationError("assignment nonce is required")
    if current > float(assignment.get("expires_at", 0)):
        raise StaleError("assignment lease expired")
    if assignment.get("cpus") != 1:
        raise ValidationError("workers run exactly one CPU thread")
    settings = validate_settings(assignment.get("settings"))
    checkpoint = validate_checkpoint(assignment.get("checkpoint"))
    steps = _validate_steps(assignment.get("steps"))
    started_at = current
    output = _run_task(task, settings, checkpoint, steps, registry)
    result = {
        "kind": RESULT_KIND,
        "assignment_id": assignment["assignment_id"],
        "job_id": assignment["job_id"],
        "worker_id": worker_id,
        "nonce": assignment["nonce"],
        "output": output,
        "started_at": started_at,
        "finished_at": float(clock()),
    }
    result["signature"] = sign_payload(result, secret)
    return result


# ---------------------------------------------------------------------------
# JSON file helpers (operator transfer)
# ---------------------------------------------------------------------------


def read_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, payload) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, sort_keys=True, indent=2)
        handle.write("\n")
    os.replace(tmp, path)


def read_secret_file(path) -> str:
    with open(path, "r", encoding="utf-8") as handle:
        secret = handle.read().strip()
    _secret_bytes(secret)
    return secret


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _low_priority():
    """Best-effort niceness for replay/worker processes."""
    try:
        os.nice(19)
    except (AttributeError, OSError):  # pragma: no cover
        pass


def cmd_init(args) -> dict:
    with Store(args.db) as store:
        if args.cpus is not None:
            store.set_capacity(args.cpus)
        return {"db": store.path, "capacity_cpus": store.capacity(),
                "gpu_enabled": store.gpu_enabled}


def cmd_capacity(args) -> dict:
    with Store(args.db) as store:
        store.set_capacity(args.cpus)
        return {"capacity_cpus": store.capacity()}


def cmd_enroll_request(args) -> dict:
    secret = read_secret_file(args.secret_file)
    request = enroll_request(args.worker_id, secret, cpus=args.cpus)
    if args.out:
        write_json(args.out, request)
        return {"request": args.out, "worker_id": request["worker_id"]}
    return request


def cmd_enroll(args) -> dict:
    request = read_json(args.request)
    if request.get("kind") != "atlas.enroll.v1":
        raise ValidationError("unexpected enrollment request kind")
    with Store(args.db) as store:
        return store.enroll(
            request["worker_id"], request["secret"],
            cpus=request.get("cpus", 1), proof=request.get("proof"),
        )


def cmd_revoke(args) -> dict:
    with Store(args.db) as store:
        return store.revoke(args.worker_id)


def cmd_submit(args) -> dict:
    request = read_json(args.request) if args.request else {}
    if not isinstance(request, dict):
        raise ValidationError("job request must be a JSON object")
    with Store(args.db) as store:
        job_id = store.submit(
            request.get("settings"), request.get("checkpoint"),
            steps=request.get("steps", 1), task=request.get("task", TASK),
        )
        return {"job_id": job_id, "status": store.job(job_id)["status"]}


def cmd_claim(args) -> dict:
    with Store(args.db) as store:
        assignment = store.claim(args.worker_id, ttl=args.ttl)
        if assignment is None:
            return {"assignment": None}
        if args.out:
            write_json(args.out, assignment)
            return {"assignment": args.out, "assignment_id": assignment["assignment_id"],
                    "job_id": assignment["job_id"], "expires_at": assignment["expires_at"]}
        return {"assignment": assignment}


def cmd_result(args) -> dict:
    with Store(args.db) as store:
        return store.accept_result(read_json(args.file))


def cmd_worker(args) -> dict:
    secret = read_secret_file(args.secret_file)
    assignment = read_json(args.assignment)
    result = process_assignment(
        assignment, secret, now=time.time, expected_worker_id=args.worker_id
    )
    write_json(args.out, result)
    return {"result": args.out, "assignment_id": result["assignment_id"],
            "job_id": result["job_id"], "done": result["output"]["done"]}


def cmd_status(args) -> dict:
    with Store(args.db) as store:
        return store.status()


def cmd_jobs(args) -> dict:
    with Store(args.db) as store:
        return {"jobs": store.jobs()}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m atlas.workers",
        description="Offline SQLite queue orchestrator for portable CPU workers.",
    )
    parser.add_argument(
        "--db", default=os.environ.get("ATLAS_WORKERS_DB", "workers.sqlite"),
        help="path to the local SQLite queue database",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create the database and optionally set CPU capacity")
    init.add_argument("--cpus", type=int)
    init.set_defaults(func=cmd_init)

    capacity = sub.add_parser("capacity", help="set reserved CPU capacity")
    capacity.add_argument("--cpus", type=int, required=True)
    capacity.set_defaults(func=cmd_capacity)

    request = sub.add_parser("enroll-request", help="build a worker enrollment request file")
    request.add_argument("--worker-id", required=True)
    request.add_argument("--secret-file", required=True)
    request.add_argument("--cpus", type=int, default=1)
    request.add_argument("--out")
    request.set_defaults(func=cmd_enroll_request)

    enroll = sub.add_parser("enroll", help="enroll a worker from a request file")
    enroll.add_argument("--request", required=True)
    enroll.set_defaults(func=cmd_enroll)

    revoke = sub.add_parser("revoke", help="revoke a worker and close its assignments")
    revoke.add_argument("--worker-id", required=True)
    revoke.set_defaults(func=cmd_revoke)

    submit = sub.add_parser("submit", help="idempotently enqueue a workflow job")
    submit.add_argument("--request", help="job request JSON: settings/checkpoint/steps")
    submit.set_defaults(func=cmd_submit)

    claim = sub.add_parser("claim", help="reserve one CPU and write a signed assignment")
    claim.add_argument("--worker-id", required=True)
    claim.add_argument("--ttl", type=float, default=DEFAULT_TTL)
    claim.add_argument("--out")
    claim.set_defaults(func=cmd_claim)

    worker = sub.add_parser("worker", help="run a signed assignment and write a signed result")
    worker.add_argument("--assignment", required=True)
    worker.add_argument("--out", required=True)
    worker.add_argument("--secret-file", required=True)
    worker.add_argument("--worker-id")
    worker.set_defaults(func=cmd_worker)

    result = sub.add_parser("result", help="accept a signed result file")
    result.add_argument("--file", required=True)
    result.set_defaults(func=cmd_result)

    status = sub.add_parser("status", help="show queue, lease and accounting state")
    status.set_defaults(func=cmd_status)

    jobs = sub.add_parser("jobs", help="list jobs")
    jobs.set_defaults(func=cmd_jobs)

    return parser


def main(argv=None, *, low_priority: bool = True) -> int:
    if low_priority:
        _low_priority()
    args = build_parser().parse_args(argv)
    try:
        payload = args.func(args)
    except WorkerError as exc:
        json.dump({"error": type(exc).__name__, "message": str(exc)}, sys.stderr)
        sys.stderr.write("\n")
        return 2
    json.dump(payload, sys.stdout, sort_keys=True, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
