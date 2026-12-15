"""Manual chat-subscription round trip: prompt out, shortlist JSON back, local score."""

import json
import sqlite3
from unittest import TestCase
from unittest.mock import patch

from atlas import journal
from atlas.challenges import generate
from atlas.research import experiment, proposal_prompt


class Subscription(TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")

        def query(sql, *values):
            cursor = self.db.execute(sql, values)
            return cursor.fetchall() if cursor.description else cursor.lastrowid

        self.query = query
        journal.init(query)
        self.parent = journal.record(query, experiment("hidden", 7))
        self.assertEqual(self.parent["id"], 1)

    def tearDown(self):
        self.db.close()

    def rows(self):
        return self.query("SELECT id,result FROM discovery ORDER BY id")

    def test_prepare_exposes_only_training_prompt(self):
        train, holdout = generate("hidden", 7)
        with patch(
            "atlas.research.call", side_effect=AssertionError("model call")
        ), patch("atlas.provider.call", side_effect=AssertionError("provider call")):
            out = journal.execute(self.query, {"prepare": self.parent["id"]})
        self.assertEqual(set(out), {"id", "prompt"})
        self.assertEqual(out["id"], self.parent["id"])
        self.assertEqual(out["prompt"], proposal_prompt(train))
        self.assertEqual(
            out["prompt"], proposal_prompt(journal.get(self.query, 1)["training"])
        )
        self.assertEqual(out["prompt"].rsplit(" Pairs: ", 1)[1], json.dumps(train))
        for hidden in ("holdout", "seed", "test", "answer", "checks", "ranked"):
            self.assertNotIn(hidden, out["prompt"])
        self.assertNotIn(json.dumps(holdout), out["prompt"])
        self.assertNotIn(str(holdout[0][1]), out["prompt"].split(" Pairs: ", 1)[0])

    def test_invalid_reply_rejected_without_child(self):
        pid = self.parent["id"]
        bad = [
            {"review": pid, "reply": "", "assistant": "Astra"},
            {"review": pid, "reply": "garbage", "assistant": "Astra"},
            {"review": pid, "reply": "[[0],[1],[1]]", "assistant": "Astra"},
            {"review": pid, "reply": "[[0],[1],[999]]", "assistant": "Astra"},
            {"review": pid, "reply": "[[0],[1],[2]]", "assistant": ""},
            {"review": pid, "reply": "[[0],[1],[2]]", "assistant": "x" * 49},
            {"review": pid, "reply": "x" * 2001, "assistant": "Astra"},
            {"review": pid, "reply": "[[0],[1],[2]]"},
            {"review": 0, "reply": "[[0],[1],[2]]", "assistant": "Astra"},
            {"review": True, "reply": "[[0],[1],[2]]", "assistant": "Astra"},
            {"review": 99, "reply": "[[0],[1],[2]]", "assistant": "Astra"},
            {"prepare": 0},
            {"prepare": "1"},
            {"prepare": 1, "agent": True},
        ]
        with patch(
            "atlas.research.call", side_effect=AssertionError("model call")
        ), patch("atlas.provider.call", side_effect=AssertionError("provider call")):
            for payload in bad:
                with self.assertRaises(ValueError):
                    journal.execute(self.query, payload)
        self.assertEqual(len(self.rows()), 1)

    def test_child_recorded_linked_and_replayable(self):
        pid = self.parent["id"]
        with patch(
            "atlas.research.call", side_effect=AssertionError("model call")
        ), patch("atlas.provider.call", side_effect=AssertionError("provider call")):
            child = journal.execute(
                self.query,
                {"review": pid, "reply": "[[0],[1],[2]]", "assistant": "Fable"},
            )
            replay = journal.execute(self.query, {"replay": child["id"]})

        stored_parent = journal.get(self.query, pid)
        self.assertNotEqual(child["id"], pid)
        self.assertEqual(child["parent"], pid)
        self.assertIn("Fable", child["proposal"]["model"])
        self.assertIn("self-reported", child["proposal"]["model"])
        self.assertEqual(len(child["proposal"]["choices"]), 3)
        self.assertTrue(child["matches"])
        self.assertIs(child["manualReview"], True)
        self.assertNotIn("manualReview", stored_parent)
        self.assertEqual(child["digest"], self.parent["digest"])
        self.assertEqual(child["ranked"], self.parent["ranked"])

        stored = journal.get(self.query, pid)
        self.assertIsNone(stored["parent"])
        self.assertIsNone(stored["proposal"])
        self.assertNotEqual(stored["proposal"], child["proposal"])

        self.assertEqual(len(self.rows()), 3)
        self.assertEqual(replay[0]["parent"], child["id"])
        self.assertTrue(replay[0]["matches"])
        self.assertNotIn("manualReview", replay[0])
        self.assertEqual(replay[0]["digest"], child["digest"])
        self.assertEqual(replay[0]["ranked"], child["ranked"])
        self.assertEqual(replay[0]["proposal"], child["proposal"])

    def test_digest_mismatch_rejected_without_child(self):
        pid = self.parent["id"]
        stored = journal.get(self.query, pid)
        stored["digest"] = "0" * 64
        self.query(
            "UPDATE discovery SET result=? WHERE id=?",
            json.dumps(stored),
            pid,
        )
        with patch(
            "atlas.research.call", side_effect=AssertionError("model call")
        ), patch("atlas.provider.call", side_effect=AssertionError("provider call")):
            with self.assertRaises(ValueError):
                journal.execute(
                    self.query,
                    {"review": pid, "reply": "[[0],[1],[2]]", "assistant": "Astra"},
                )
        self.assertEqual(len(self.rows()), 1)

    def test_offline_never_contacts_provider(self):
        with patch(
            "atlas.research.call", side_effect=AssertionError("model call")
        ), patch("atlas.provider.call", side_effect=AssertionError("provider call")):
            prepared = journal.execute(self.query, {"prepare": self.parent["id"]})
            child = journal.execute(
                self.query,
                {"review": self.parent["id"], "reply": "[[0],[1],[2]]", "assistant": "Neon"},
            )
            journal.execute(self.query, {"replay": child["id"]})
        self.assertEqual(prepared["id"], self.parent["id"])
        self.assertIsNone(child["proposal"].get("error"))
