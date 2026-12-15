"""Tests for the offline atlas.workers queue orchestrator.

Run: .venv/bin/python -m unittest discover -s tests -p 'test_workers.py' -v
No network, GPU, shell or external services are used.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from atlas import workers  # noqa: E402

TASK = workers.TASK


def deterministic_workflow(settings, checkpoint=None, steps=1):
    """Stand-in for atlas.workflow.run until the real workflow lands."""
    state = dict(checkpoint or {})
    state["count"] = int(state.get("count", 0)) + int(steps)
    total = int(settings.get("total", 3))
    state["name"] = settings.get("name", "anonymous")
    return {
        "job_id": "mock-" + state["name"],
        "checkpoint": state,
        "done": state["count"] >= total,
    }


class Clock:
    def __init__(self, value=1_000.0):
        self.value = float(value)

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += float(seconds)


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "workers.sqlite")
        self.clock = Clock()
        self.registry = {TASK: deterministic_workflow}
        self.secret = "w0-secret-0123456789abcdef"
        self.store = workers.Store(
            self.db, now=self.clock, registry=self.registry
        )
        self.store.set_capacity(2)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()
        workers.unregister_task(TASK)

    # helpers -------------------------------------------------------------
    def enroll(self, worker_id="w1", secret=None, cpus=1):
        secret = secret or self.secret
        return self.store.enroll(
            worker_id, secret, cpus=cpus,
            proof=workers.enrollment_proof(worker_id, secret),
        )

    def submit(self, total=3, name="alpha", steps=1):
        return self.store.submit(
            {"name": name, "total": total}, None, steps=steps
        )

    def claim(self, worker_id="w1", ttl=60.0, secret=None):
        assignment = self.store.claim(worker_id, ttl=ttl)
        self.assertIsNotNone(assignment)
        return assignment

    def run_worker(self, assignment, secret=None):
        return workers.process_assignment(
            assignment,
            secret or self.secret,
            registry=self.registry,
            now=self.clock,
            expected_worker_id=assignment["worker_id"],
        )


class EnrollmentTests(BaseCase):
    def test_proof_required_and_verified(self):
        with self.assertRaises(workers.EnrollmentError):
            self.store.enroll("w1", self.secret)
        with self.assertRaises(workers.EnrollmentError):
            self.store.enroll("w1", self.secret, proof="0" * 64)
        with self.assertRaises(workers.ValidationError):
            self.store.enroll("bad id!", self.secret,
                              proof=workers.enrollment_proof("bad id!", self.secret))
        out = self.enroll()
        self.assertEqual(out["status"], "active")
        self.assertNotIn("secret", out)

    def test_enrollment_is_idempotent_but_not_rekeyable(self):
        first = self.enroll()
        again = self.enroll()
        self.assertTrue(first["enrolled"])
        self.assertFalse(again["enrolled"])
        with self.assertRaises(workers.EnrollmentError):
            self.store.enroll(
                "w1", "different-secret-123456",
                proof=workers.enrollment_proof("w1", "different-secret-123456"),
            )

    def test_short_secret_rejected(self):
        with self.assertRaises(workers.ValidationError):
            self.store.enroll("w1", "short", proof="x")

    def test_worker_secret_not_exposed_in_status(self):
        self.enroll()
        status = self.store.status()
        self.assertNotIn("secret_hex", json.dumps(status))
        self.assertFalse(status["gpu_enabled"])


class SubmissionTests(BaseCase):
    def test_job_ids_are_idempotent(self):
        self.enroll()
        first = self.submit()
        second = self.submit()
        self.assertEqual(first, second)
        self.assertEqual(len(self.store.jobs()), 1)
        other = self.submit(name="beta")
        self.assertNotEqual(first, other)
        self.assertEqual(len(self.store.jobs()), 2)

    def test_task_allowlist(self):
        with self.assertRaises(workers.ValidationError):
            self.store.submit({}, task="os.system")
        with self.assertRaises(workers.ValidationError):
            workers.register_task("evil.plugin", lambda **_: None)

    def test_gpu_disabled(self):
        with self.assertRaises(workers.ValidationError):
            self.store.submit({"gpu": True})
        with self.assertRaises(workers.ValidationError):
            self.store.submit({"nested": {"use_cuda": 1}})
        with self.assertRaises(workers.ValidationError):
            self.store.submit({"device": "cuda:0"})
        self.assertFalse(self.store.gpu_enabled)

    def test_checkpoint_validation(self):
        for bad in ([1, 2], "text", 3, {"x": object()}, {"x": float("nan")}):
            with self.assertRaises(workers.ValidationError):
                self.store.submit({}, bad)
        self.assertEqual(workers.validate_checkpoint({"ok": [1, True, None]}),
                         {"ok": [1, True, None]})

    def test_invalid_steps(self):
        for bad in (0, -1, True, 1.5, workers.MAX_STEPS + 1):
            with self.assertRaises(workers.ValidationError):
                self.store.submit({}, steps=bad)


class ClaimTests(BaseCase):
    def test_capacity_and_gpu_reservation(self):
        self.enroll("w1")
        self.enroll("w2")
        self.store.set_capacity(1)
        self.submit()
        assignment = self.claim("w1")
        self.assertIsNone(self.store.claim("w2"))
        self.assertFalse(assignment["gpu"])
        self.assertEqual(assignment["cpus"], 1)
        self.assertEqual(self.store.status()["reserved_cpus"], 1)

    def test_claim_is_idempotent_while_open(self):
        self.enroll()
        self.submit()
        first = self.claim("w1")
        second = self.claim("w1")
        self.assertEqual(first["assignment_id"], second["assignment_id"])
        self.assertEqual(first["nonce"], second["nonce"])
        self.assertEqual(first["signature"], second["signature"])
        self.assertEqual(self.store.status()["reserved_cpus"], 1)

    def test_claim_without_capacity_returns_none(self):
        self.enroll()
        self.store.set_capacity(0)
        self.submit()
        self.assertIsNone(self.store.claim("w1"))

    def test_unknown_or_revoked_worker_cannot_claim(self):
        self.submit()
        with self.assertRaises(workers.EnrollmentError):
            self.store.claim("ghost")
        self.enroll()
        self.store.revoke("w1")
        with self.assertRaises(workers.EnrollmentError):
            self.store.claim("w1")


class AcceptanceTests(BaseCase):
    def test_full_acceptance_persists_checkpoint(self):
        self.enroll()
        job_id = self.submit(total=2, steps=1)
        first = self.claim("w1")
        self.assertEqual(first["job_id"], job_id)
        self.assertIsNone(first["checkpoint"])

        result = self.run_worker(first)
        self.assertEqual(result["kind"], workers.RESULT_KIND)
        accepted = self.store.accept_result(result)
        self.assertEqual(accepted["status"], "accepted")
        self.assertFalse(accepted["done"])
        job = self.store.job(job_id)
        self.assertEqual(job["status"], "queued")
        self.assertEqual(json.loads(job["checkpoint_json"]), {"count": 1, "name": "alpha"})
        self.assertEqual(self.store.accounting()[0]["units"], 1)

        # Resume: the next assignment carries the persisted checkpoint.
        second = self.claim("w1")
        self.assertEqual(second["checkpoint"], {"count": 1, "name": "alpha"})
        accepted2 = self.store.accept_result(self.run_worker(second))
        self.assertEqual(accepted2["status"], "accepted")
        self.assertTrue(accepted2["done"])
        job = self.store.job(job_id)
        self.assertEqual(job["status"], "done")
        self.assertEqual(json.loads(job["checkpoint_json"]), {"count": 2, "name": "alpha"})
        self.assertEqual(self.store.accounting()[0]["units"], 2)

    def test_duplicate_acceptance_is_idempotent_and_not_charged_twice(self):
        self.enroll()
        self.submit(total=1, steps=2)
        assignment = self.claim("w1")
        result = self.run_worker(assignment)
        first = self.store.accept_result(result)
        second = self.store.accept_result(result)
        self.assertEqual(first["status"], "accepted")
        self.assertEqual(second["status"], "duplicate")
        accounting = self.store.accounting()
        self.assertEqual(len(accounting), 1)
        self.assertEqual(accounting[0]["units"], 2)
        self.assertEqual(accounting[0]["entries"], 1)

    def test_forged_signature_rejected(self):
        self.enroll()
        self.submit()
        assignment = self.claim("w1")
        result = self.run_worker(assignment)
        result["output"]["checkpoint"] = {"count": 99}
        outcome = self.store.accept_result(result)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("signature", outcome["reason"])
        self.assertEqual(self.store.accounting(), [])

    def test_tampered_assignment_rejected_by_worker(self):
        self.enroll()
        self.submit()
        assignment = self.claim("w1")
        assignment["steps"] = 100
        with self.assertRaises(workers.SignatureError):
            self.run_worker(assignment)

    def test_nonce_mismatch_rejected(self):
        self.enroll()
        self.submit()
        assignment = self.claim("w1")
        result = self.run_worker(assignment)
        result["nonce"] = "f" * 32
        result["signature"] = workers.sign_payload(result, self.secret)
        outcome = self.store.accept_result(result)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("nonce", outcome["reason"])

    def test_replay_mismatch_rejected_and_job_requeued(self):
        self.enroll()
        job_id = self.submit()
        assignment = self.claim("w1")
        result = self.run_worker(assignment)
        result["output"]["checkpoint"] = {"count": 7, "name": "alpha"}
        result["signature"] = workers.sign_payload(result, self.secret)
        outcome = self.store.accept_result(result)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("replay", outcome["reason"])
        job = self.store.job(job_id)
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["attempts"], 1)
        self.assertEqual(self.store.accounting(), [])

    def test_stale_result_rejected_and_job_resumes(self):
        self.enroll()
        job_id = self.submit(total=3)
        assignment = self.claim("w1", ttl=10.0)
        result = self.run_worker(assignment)
        self.clock.advance(11)
        outcome = self.store.accept_result(result)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("expired", outcome["reason"])
        self.assertEqual(self.store.job(job_id)["status"], "queued")
        self.clock.advance(1)

        retry = self.claim("w1", ttl=10.0)
        self.assertNotEqual(retry["assignment_id"], assignment["assignment_id"])
        accepted = self.store.accept_result(self.run_worker(retry))
        self.assertEqual(accepted["status"], "accepted")
        self.assertEqual(self.store.job(job_id)["status"], "queued")
        self.assertEqual(self.store.accounting()[0]["units"], 1)

    def test_revoked_worker_results_rejected_without_charges(self):
        self.enroll()
        self.submit()
        assignment = self.claim("w1")
        result = self.run_worker(assignment)
        revoked = self.store.revoke("w1")
        self.assertEqual(revoked["assignments"], 1)
        outcome = self.store.accept_result(result)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("revoked", outcome["reason"])
        self.assertEqual(self.store.accounting(), [])
        self.assertEqual(self.store.status()["reserved_cpus"], 0)

    def test_replay_unavailable_rejects_without_charging(self):
        self.store.registry = None
        workers.unregister_task(TASK)
        self.enroll()
        self.submit()
        assignment = self.claim("w1")
        result = workers.process_assignment(
            assignment, self.secret, registry=self.registry, now=self.clock
        )
        outcome = self.store.accept_result(result)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("replay", outcome["reason"])
        self.assertEqual(self.store.accounting(), [])

    def test_unknown_assignment_rejected(self):
        self.enroll()
        self.submit()
        assignment = self.claim("w1")
        result = self.run_worker(assignment)
        result["assignment_id"] = "asg_deadbeef"
        result["signature"] = workers.sign_payload(result, self.secret)
        outcome = self.store.accept_result(result)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("unknown assignment", outcome["reason"])


class LeaseTests(BaseCase):
    def test_expired_lease_returns_capacity(self):
        self.enroll()
        self.store.set_capacity(1)
        self.submit()
        self.claim("w1", ttl=5.0)
        self.assertEqual(self.store.status()["reserved_cpus"], 1)
        self.clock.advance(6)
        status = self.store.status()
        self.assertEqual(status["reserved_cpus"], 0)
        self.assertEqual(status["assignments"].get("expired"), 1)

    def test_checkpoint_snapshot_is_used_for_replay(self):
        self.enroll()
        self.submit(total=5, steps=1)
        first = self.claim("w1")
        self.store.accept_result(self.run_worker(first))
        second = self.claim("w1")
        self.assertEqual(second["checkpoint"], {"count": 1, "name": "alpha"})
        # Advance the clock so the first assignment expires; its snapshot stays intact.
        self.clock.advance(61)
        self.store.expire()
        third = self.claim("w1")
        self.assertEqual(third["checkpoint"], {"count": 1, "name": "alpha"})


class CliTests(BaseCase):
    def call(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = workers.main(["--db", self.db] + argv, low_priority=False)
        return code, out.getvalue(), err.getvalue()

    def test_cli_operator_round_trip(self):
        workers.register_task(TASK, deterministic_workflow, replace=True)
        tmp = self.tmp.name
        secret_file = os.path.join(tmp, "w1.secret")
        with open(secret_file, "w", encoding="utf-8") as handle:
            handle.write(self.secret + "\n")

        self.assertEqual(self.call(["init", "--cpus", "1"])[0], 0)
        request_file = os.path.join(tmp, "enroll.json")
        code, _, _ = self.call([
            "enroll-request", "--worker-id", "w1",
            "--secret-file", secret_file, "--out", request_file,
        ])
        self.assertEqual(code, 0)
        self.assertEqual(self.call(["enroll", "--request", request_file])[0], 0)

        job_file = os.path.join(tmp, "job.json")
        workers.write_json(job_file, {"settings": {"name": "cli", "total": 1}, "steps": 2})
        code, out, _ = self.call(["submit", "--request", job_file])
        self.assertEqual(code, 0)
        job_id = json.loads(out)["job_id"]

        assignment_file = os.path.join(tmp, "assignment.json")
        code, out, _ = self.call([
            "claim", "--worker-id", "w1", "--ttl", "60",
            "--out", assignment_file,
        ])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["job_id"], job_id)

        result_file = os.path.join(tmp, "result.json")
        code, out, _ = self.call([
            "worker", "--assignment", assignment_file, "--out", result_file,
            "--secret-file", secret_file, "--worker-id", "w1",
        ])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["done"])

        code, out, _ = self.call(["result", "--file", result_file])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "accepted")

        code, out, _ = self.call(["status"])
        self.assertEqual(code, 0)
        status = json.loads(out)
        self.assertEqual(status["jobs"].get("done"), 1)
        self.assertEqual(status["accounting"][0]["units"], 2)
        self.assertFalse(status["gpu_enabled"])

        code, out, _ = self.call(["revoke", "--worker-id", "w1"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "revoked")

    def test_cli_reports_protocol_errors(self):
        with open(os.path.join(self.tmp.name, "bad.json"), "w", encoding="utf-8") as h:
            h.write("{}")
        code, _, err = self.call(["enroll", "--request",
                                  os.path.join(self.tmp.name, "bad.json")])
        self.assertEqual(code, 2)
        self.assertIn("ValidationError", err)


if __name__ == "__main__":
    unittest.main()
