import contextlib
import json
import random
import sys
import types
import unittest
from email.message import Message
from unittest import mock

from atlas import labs, server


def loader(name):
    if name not in labs.MODULES.values():
        raise ImportError(name)
    import importlib

    return importlib.import_module(name)


class Fake:
    """Stand-in pure module recording how run() was called."""

    def __init__(self, name, result=None):
        self.name = name
        self.calls = []
        self.result = result or {
            "status": "ok",
            "metrics": {"k": 1},
            "rows": [{"a": 1, "b": 2}],
            "assumptions": ["pure"],
        }

    def example(self):
        return {"n": 1}

    def mars_example(self):
        return {"study": "mars", "n": 2}

    def run(self, settings, **kw):
        self.calls.append((settings, kw))
        out = dict(self.result)
        if self.name == "atlas.workflow":
            out.update(graph=[{"id": "objective"}], checkpoint={"phase": "x"}, done=True,
                       job_id="abc")
        return out


def fake_loader(mods):
    def load(name):
        if name not in mods:
            raise ImportError(name)
        return mods[name]

    return load


class Examples(unittest.TestCase):
    def test_all_kinds(self):
        mods = {n: Fake(n) for n in set(labs.MODULES.values())}
        out = labs.kinds(fake_loader(mods))
        self.assertEqual(set(out), {"foundry", "settlement", "workflow", "orbit", "mars"})
        self.assertEqual(out["mars"]["study"], "mars")
        self.assertEqual(out["orbit"], {"n": 1})
        self.assertEqual(out["workflow"], {"n": 1})
        json.dumps(out, allow_nan=False)

    def test_missing_modules_skipped(self):
        self.assertEqual(labs.kinds(fake_loader({"atlas.foundry": Fake("atlas.foundry")})),
                         {"foundry": {"n": 1}})

    def test_real_examples_round_trip(self):
        found = labs.kinds(loader)
        for kind, settings in found.items():
            json.dumps(settings, allow_nan=False)

    def test_no_hidden_modules(self):
        self.assertNotIn("atlas.search", labs.MODULES.values())
        with self.assertRaises(ImportError):
            loader("atlas.search")


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.mods = {n: Fake(n) for n in set(labs.MODULES.values())}
        self.load = fake_loader(self.mods)

    def test_each_kind_routes(self):
        for kind, name in labs.MODULES.items():
            out = labs.run({"kind": kind, "settings": {}}, self.load)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(self.mods[name].calls[-1][0], {})
            self.assertEqual(out["metrics"], {"k": 1})
            self.assertEqual(out["rows"], [{"a": 1, "b": 2}])
            self.assertEqual(out["assumptions"], ["pure"])

    def test_orbit_and_mars_share_studies(self):
        labs.run({"kind": "orbit", "settings": {}}, self.load)
        labs.run({"kind": "mars", "settings": {}}, self.load)
        self.assertEqual(len(self.mods["atlas.studies"].calls), 2)

    def test_workflow_default_step(self):
        out = labs.run({"kind": "workflow", "settings": {}}, self.load)
        settings, kw = self.mods["atlas.workflow"].calls[-1]
        self.assertEqual(kw, {"steps": 1})
        self.assertTrue(out["done"])
        self.assertEqual(out["checkpoint"], {"phase": "x"})
        self.assertEqual(out["graph"], [{"id": "objective"}])
        self.assertEqual(out["job_id"], "abc")

    def test_workflow_steps_survive_browser_json(self):
        def browser(value):
            # JavaScript serializes 60.0 as 60.
            if isinstance(value, dict):
                return {k: browser(v) for k, v in value.items()}
            if isinstance(value, list):
                return [browser(v) for v in value]
            return int(value) if isinstance(value, float) and value.is_integer() else value

        settings = browser(labs.example("workflow", loader))
        request = {"kind": "workflow", "settings": settings, "steps": 1}
        out = labs.run(request, loader)
        for _ in range(64):
            if out["done"]:
                break
            out = labs.run({**request, "checkpoint": browser(out["checkpoint"])}, loader)
        self.assertTrue(out["done"])
        whole = labs.run({**request, "steps": 64}, loader)
        self.assertEqual(browser(out["rows"]), browser(whole["rows"]))
        for key, value in (("candidate", 2), ("deadline_s", 61), ("done", 1)):
            with self.subTest(key), self.assertRaises(ValueError):
                labs.run({**request, "checkpoint": {**out["checkpoint"], key: value}}, loader)

    def test_workflow_checkpoint(self):
        labs.run({"kind": "workflow", "settings": {}, "checkpoint": {"p": 1}, "steps": 2}, self.load)
        self.assertEqual(self.mods["atlas.workflow"].calls[-1][1],
                         {"checkpoint": {"p": 1}, "steps": 2})

    def test_workflow_from_previous(self):
        first = labs.run({"kind": "workflow", "settings": {}}, self.load)
        labs.run({"kind": "workflow", "settings": {}, "checkpoint": first["checkpoint"]}, self.load)
        self.assertEqual(self.mods["atlas.workflow"].calls[-1][1],
                         {"checkpoint": {"phase": "x"}, "steps": 1})

    def test_invalid_dispatch(self):
        bad = [
            None, [], "workflow", 3,
            {}, {"kind": "nope", "settings": {}},
            {"kind": "search", "settings": {}},
            {"kind": "workflow"},
            {"kind": "workflow", "settings": []},
            {"kind": "workflow", "settings": {}, "user": "x"},
            {"kind": "foundry", "settings": {}, "steps": 1},
            {"kind": "orbit", "settings": {}, "checkpoint": {}},
            {"kind": "workflow", "settings": {}, "checkpoint": []},
            {"kind": "workflow", "settings": {}, "steps": 0},
            {"kind": "workflow", "settings": {}, "steps": -1},
            {"kind": "workflow", "settings": {}, "steps": True},
            {"kind": "workflow", "settings": {}, "steps": 1.5},
            {"kind": "workflow", "settings": {}, "steps": "1"},
        ]
        for request in bad:
            with self.assertRaises(ValueError, msg=repr(request)):
                labs.run(request, self.load)

    def test_rejects_non_finite(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                labs.run({"kind": "foundry", "settings": {"x": value}}, self.load)
            with self.assertRaises(ValueError):
                labs.run({"kind": "workflow", "settings": {}, "checkpoint": {"x": value}}, self.load)

    def test_rejects_deep_nesting(self):
        deep = {}
        node = deep
        for _ in range(200):
            node["n"] = {}
            node = node["n"]
        with self.assertRaises(ValueError):
            labs.run({"kind": "foundry", "settings": deep}, self.load)

    def test_non_json_values(self):
        for value in ({1: 2}, {1, 2}, b"x", object()):
            with self.assertRaises(ValueError):
                labs.run({"kind": "foundry", "settings": {"x": value}}, self.load)

    def test_rows_normalised(self):
        fake = self.mods["atlas.foundry"]
        fake.result = {"status": "ok", "metrics": {}, "rows": [{"a": 1}, {"a": 2}],
                       "assumptions": []}
        out = labs.run({"kind": "foundry", "settings": {}}, self.load)
        self.assertEqual(out["rows"], [{"a": 1}, {"a": 2}])
        self.assertEqual(out["status"], "ok")

    def test_module_rejection_is_value_error(self):
        fake = self.mods["atlas.foundry"]
        fake.run = mock.Mock(side_effect=ValueError("bad"))
        with self.assertRaises(ValueError):
            labs.run({"kind": "foundry", "settings": {}}, self.load)

    def test_settings_not_aliased(self):
        settings = {"n": [1, 2]}
        labs.run({"kind": "foundry", "settings": settings}, self.load)
        self.assertEqual(settings, {"n": [1, 2]})


class NoAliasSecurity(unittest.TestCase):
    def test_loader_rejects_others(self):
        with self.assertRaises(ImportError):
            server.Handler.lab_loader("atlas.search")
        with self.assertRaises(ImportError):
            server.Handler.lab_loader("os")

    def test_allowed(self):
        self.assertIs(server.Handler.lab_loader("atlas.foundry"), sys.modules.get("atlas.foundry") or server.Handler.lab_loader("atlas.foundry"))


class Handler(unittest.TestCase):
    def handler(self, body=b"", ctype="application/json"):
        h = server.Handler.__new__(server.Handler)
        h.command = "POST"
        h.path = "/lab/run"
        h.query = ""
        h.rfile = types.SimpleNamespace(read=lambda n: body[:n])
        h.headers = Message()
        h.headers["Content-Length"] = str(len(body)) if body else "0"
        h.headers["Content-Type"] = ctype
        sent = {}
        h.reply = lambda data, status=200, mime="application/json": sent.update(
            data=data, status=status
        )
        return h, sent

    def test_bad_body(self):
        for body, ctype in ((b"", "application/json"), (b"[]", "application/json"),
                            (b"{", "application/json"), (b"{}", "text/plain")):
            h, sent = self.handler(body, ctype)
            h.lab_run(len(body))
            self.assertEqual(sent["status"], 400, body)

    def test_too_large(self):
        h, sent = self.handler(b"{}")
        h.lab_run(262145)
        self.assertEqual(sent["status"], 400)

    def test_real_run_foundry(self):
        if not hasattr(sys.modules.get("atlas.foundry"), "run"):
            self.skipTest("foundry absent")
        body = json.dumps({"kind": "foundry", "settings": labs.example("foundry", loader)}).encode()
        h, sent = self.handler(body)
        h.lab_run(len(body))
        self.assertIn(sent["status"], (200, 400, 422), sent)
        if sent["status"] == 200:
            out = json.loads(sent["data"])
            self.assertIsInstance(out["metrics"], dict)
            self.assertIsInstance(out["rows"], list)

    def test_not_post(self):
        h, sent = self.handler(b"{}")
        h.command = "GET"
        h.lab_run(2)
        self.assertEqual(sent["status"], 404)

    def test_busy(self):
        body = b'{"kind":"foundry","settings":{}}'
        h, sent = self.handler(body)
        server.compute.acquire()
        try:
            h.lab_run(len(body))
        finally:
            server.compute.release()
        self.assertEqual(sent["status"], 409)


class Consent(unittest.TestCase):
    def test_every_cloud_needs_consent(self):
        with open(server.__file__) as fh:
            source = fh.read()
        self.assertNotIn('provider_name() == "deepseek"', source)
        self.assertEqual(source.count('provider_name() not in ("offline", "local")'), 2)


if __name__ == "__main__":
    unittest.main()
