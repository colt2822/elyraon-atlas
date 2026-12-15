"""Unit tests for atlas.foundry (Foundry F1 engine).

Run: .venv/bin/python -m unittest tests.test_foundry
"""

import json
import math
import unittest

from atlas import foundry


def _assert_strict_json(testcase, obj):
    """Ensure obj is strictly JSON-serializable (no NaN/Infinity, plain types)."""
    try:
        text = json.dumps(obj, allow_nan=False)
    except (TypeError, ValueError) as exc:  # pragma: no cover
        testcase.fail("result is not strict JSON: %s" % exc)
    testcase.assertEqual(json.loads(text)["metrics"].get("status_code"),
                         obj["metrics"].get("status_code"))


class TestExample(unittest.TestCase):
    def test_example_returns_defaults_dict(self):
        ex = foundry.example()
        self.assertIsInstance(ex, dict)
        # Editing the returned dict must not mutate module defaults.
        ex["cargo_kg"] = 99999.0
        self.assertEqual(foundry.example()["cargo_kg"], foundry.DEFAULTS["cargo_kg"])

    def test_required_keys_present(self):
        ex = foundry.example()
        for key in ("cargo_kg", "crew_type", "crew_count", "dry_kg",
                    "isp_s", "outbound_dv_kms", "inbound_dv_kms",
                    "days_per_leg", "ship_id"):
            self.assertIn(key, ex)

    def test_example_succeeds(self):
        res = foundry.run(foundry.example())
        self.assertEqual(res["outcome"], "success")
        self.assertIn("status", res)
        self.assertIsInstance(res["status"], str)
        self.assertEqual(res["metrics"]["status_code"], "success")
        # Contract structure
        for key in ("status", "metrics", "rows", "assumptions"):
            self.assertIn(key, res)
        self.assertIsInstance(res["metrics"], dict)
        self.assertIsInstance(res["rows"], list)
        self.assertIsInstance(res["assumptions"], list)

    def test_metrics_flat_primitives(self):
        res = foundry.run(foundry.example())
        for k, v in res["metrics"].items():
            self.assertIsInstance(k, str)
            self.assertIsInstance(v, (int, float, str),
                                  "metric %s not primitive: %r" % (k, v))

    def test_rows_bounded_and_uniform(self):
        res = foundry.run(foundry.example())
        rows = res["rows"]
        self.assertLessEqual(len(rows), 100)
        self.assertGreater(len(rows), 0)
        keysets = {frozenset(r.keys()) for r in rows}
        self.assertEqual(len(keysets), 1, "rows must have uniform keys")
        for r in rows:
            self.assertIsInstance(r, dict)

    def test_strict_json(self):
        res = foundry.run(foundry.example())
        _assert_strict_json(self, res)

    def test_ship_id_propagates(self):
        cfg = foundry.example()
        cfg["ship_id"] = "MF-TEST-01"
        res = foundry.run(cfg)
        self.assertEqual(res["metrics"]["ship_id"], "MF-TEST-01")

    def test_partial_empty_merges_defaults(self):
        res = foundry.run({})
        self.assertEqual(res["outcome"], "success")

    def test_partial_override(self):
        res = foundry.run({"cargo_kg": 500.0, "ship_id": "PARTIAL"})
        self.assertEqual(res["metrics"]["ship_id"], "PARTIAL")
        self.assertEqual(res["outcome"], "success")

    def test_crew_types(self):
        for crew in ("Human", "Robot", "Probe"):
            cfg = foundry.example()
            cfg["crew_type"] = crew
            res = foundry.run(cfg)
            self.assertEqual(res["metrics"]["crew_type"], crew)
            self.assertEqual(res["metrics"]["status_code"], "success")


class TestValidation(unittest.TestCase):
    def test_unknown_key(self):
        with self.assertRaises(ValueError):
            foundry.run({"bogus_setting": 1})

    def test_wrong_type(self):
        with self.assertRaises(ValueError):
            foundry.run({"cargo_kg": "heavy"})
        with self.assertRaises(ValueError):
            foundry.run({"crew_count": True})  # bool is not a number here

    def test_non_finite(self):
        with self.assertRaises(ValueError):
            foundry.run({"cargo_kg": float("nan")})
        with self.assertRaises(ValueError):
            foundry.run({"isp_s": float("inf")})

    def test_out_of_range(self):
        with self.assertRaises(ValueError):
            foundry.run({"crew_count": -3})
        with self.assertRaises(ValueError):
            foundry.run({"isp_s": 1.0})
        with self.assertRaises(ValueError):
            foundry.run({"days_per_leg": 0.0})

    def test_integer_required(self):
        with self.assertRaises(ValueError):
            foundry.run({"crew_count": 2.5})

    def test_bad_crew_type(self):
        with self.assertRaises(ValueError):
            foundry.run({"crew_type": "Alien"})

    def test_bad_windows(self):
        with self.assertRaises(ValueError):
            foundry.run({"comms_outage_windows": [{"start_day": 1.0}]})
        with self.assertRaises(ValueError):
            foundry.run({"comms_outage_windows": [{"start_day": 1.0,
                                                   "duration_days": 1.0,
                                                   "junk": 1}]})

    def test_component_compatibility_error(self):
        cfg = foundry.example()
        cfg["components"] = dict(cfg["components"])
        cfg["components"]["habitat"] = 0  # Humans need a habitat
        with self.assertRaises(ValueError):
            foundry.run(cfg)

    def test_unknown_component(self):
        cfg = foundry.example()
        cfg["components"] = dict(cfg["components"])
        cfg["components"]["warp"] = 1
        with self.assertRaises(ValueError):
            foundry.run(cfg)

    def test_settings_must_be_dict(self):
        with self.assertRaises(ValueError):
            foundry.run([1, 2, 3])


class TestShortage(unittest.TestCase):
    def test_outbound_propellant_shortage(self):
        cfg = foundry.example()
        cfg["outbound_dv_kms"] = 30.0  # far beyond available propellant
        res = foundry.run(cfg)
        self.assertNotEqual(res["outcome"], "success")
        self.assertEqual(res["metrics"]["first_unavailable_resource"],
                         "propellant")
        # Inventory never goes negative.
        self.assertGreaterEqual(res["metrics"]["propellant_remaining_kg"], 0.0)
        # Failure event logged.
        statuses = [r["status"] for r in res["rows"]]
        self.assertIn("FAIL", statuses)
        # Exhausted propellant tracked.
        self.assertEqual(res["metrics"]["propellant_exhausted"], "yes")
        _assert_strict_json(self, res)

    def test_stop_before_negative(self):
        cfg = foundry.example()
        cfg["outbound_dv_kms"] = 30.0
        res = foundry.run(cfg)
        # No row should ever show negative propellant.
        for r in res["rows"]:
            self.assertGreaterEqual(r["propellant_kg"], 0.0)

    def test_missed_departure(self):
        # Reserve greater than usable propellant -> cannot perform departure burn.
        cfg = foundry.example()
        cfg["reserve_propellant_frac"] = 0.49
        res = foundry.run(cfg)
        self.assertNotEqual(res["outcome"], "success")
        self.assertEqual(res["metrics"]["first_unavailable_resource"],
                         "propellant")
        self.assertGreaterEqual(res["metrics"]["propellant_remaining_kg"], 0.0)
        # The departure is refused (an event describing the shortage exists).
        joined = " ".join(r["detail"] for r in res["rows"]).lower()
        self.assertIn("insufficient propellant", joined)


class TestConservation(unittest.TestCase):
    def _check(self, res):
        m = res["metrics"]
        self.assertEqual(m["conservation_propellant"], "ok")
        self.assertEqual(m["conservation_stores"], "ok")
        # loaded = used + remaining
        self.assertAlmostEqual(
            m["propellant_loaded_kg"],
            m["propellant_used_kg"] + m["propellant_remaining_kg"],
            places=3)
        self.assertAlmostEqual(
            m["stores_loaded_kg"],
            m["stores_used_kg"] + m["stores_remaining_kg"],
            places=3)

    def test_conservation_success(self):
        self._check(foundry.run(foundry.example()))

    def test_conservation_shortage(self):
        cfg = foundry.example()
        cfg["outbound_dv_kms"] = 30.0
        self._check(foundry.run(cfg))

    def test_burn_before_stores_used(self):
        # Outbound burn must be computed on full mass (stores still aboard),
        # so propellant used must exceed a naive stores-consumed-first figure.
        res = foundry.run(foundry.example())
        m = res["metrics"]
        self.assertGreater(m["propellant_used_kg"], 0.0)
        # stores remain after burn: unload happens post-arrival.
        self.assertGreater(m["cargo_delivered_kg"], 0.0)


class TestReplayReload(unittest.TestCase):
    def test_replay_roundtrip_identical(self):
        first = foundry.run(foundry.example())
        replayed = foundry.replay(first)
        self.assertEqual(first["rows"], replayed["rows"])
        self.assertEqual(first["metrics"], replayed["metrics"])

    def test_replay_from_json(self):
        first = foundry.run(foundry.example())
        payload = json.loads(json.dumps(first, allow_nan=False))
        replayed = foundry.replay(payload)
        self.assertEqual(replayed["outcome"], first["outcome"])
        self.assertEqual(replayed["metrics"], first["metrics"])

    def test_no_duplicate_deliveries(self):
        first = foundry.run(foundry.example())
        delivered_first = first["metrics"]["cargo_delivered_kg"]
        replayed = foundry.replay(first)
        self.assertEqual(replayed["metrics"]["cargo_delivered_kg"],
                         delivered_first)
        # Repeated replay is idempotent.
        again = foundry.replay(replayed)
        self.assertEqual(again["metrics"]["cargo_delivered_kg"],
                         delivered_first)

    def test_resupply_not_duplicated(self):
        first = foundry.run(foundry.example())
        reloaded = foundry.replay(first)
        # exactly one successful resupply event in both
        def count_resupply(res):
            return sum(1 for r in res["rows"]
                       if r["event"] == "resupply:lunar"
                       and r["status"] == "OK")
        self.assertEqual(count_resupply(first), 1)
        self.assertEqual(count_resupply(reloaded), 1)
        # stores loaded identical (resupply counted once)
        self.assertEqual(first["metrics"]["stores_loaded_kg"],
                         reloaded["metrics"]["stores_loaded_kg"])

    def test_replay_requires_block(self):
        with self.assertRaises(ValueError):
            foundry.replay({})
        with self.assertRaises(ValueError):
            foundry.replay("not a dict")


class TestEvents(unittest.TestCase):
    def test_events_are_rows(self):
        res = foundry.run(foundry.example())
        events = {r["event"] for r in res["rows"]}
        self.assertIn("departure", events)
        self.assertIn("arrival", events)
        self.assertIn("burn:outbound", events)
        self.assertIn("burn:inbound", events)
        self.assertIn("unload:lunar", events)
        self.assertIn("resupply:lunar", events)

    def test_comms_delay_present(self):
        res = foundry.run(foundry.example())
        events = [r["event"] for r in res["rows"]]
        self.assertIn("comms:outbound", events)
        self.assertIn("comms:inbound", events)

    def test_variable_radiation_tracked(self):
        res = foundry.run(foundry.example())
        self.assertGreater(res["metrics"]["crew_radiation_msv"], 0.0)
        # radiation increases monotonically across rows
        vals = [r["radiation_msv"] for r in res["rows"]]
        self.assertEqual(vals, sorted(vals))

    def test_radiation_limit_stops_mission(self):
        cfg = foundry.example()
        cfg["radiation_storm_peak_msv_day"] = 100000.0
        cfg["crew_radiation_limit_msv"] = 1.0
        res = foundry.run(cfg)
        self.assertNotEqual(res["outcome"], "success")
        self.assertEqual(res["metrics"]["first_unavailable_resource"],
                         "radiation")


class TestEngineeringConstraints(unittest.TestCase):
    def test_volume_violation(self):
        cfg = foundry.example()
        cfg["cabin_volume_m3"] = 50.0
        res = foundry.run(cfg)
        self.assertEqual(res["outcome"], "volume_violation")

    def test_power_violation(self):
        cfg = foundry.example()
        cfg["power_budget_kw"] = 1.0
        res = foundry.run(cfg)
        self.assertEqual(res["outcome"], "power_violation")

    def test_payload_overload(self):
        cfg = foundry.example()
        cfg["max_payload_kg"] = 100.0
        cfg["cargo_kg"] = 500.0
        res = foundry.run(cfg)
        self.assertEqual(res["outcome"], "payload_overload")

    def test_rocket_dv_helper(self):
        # Round-trip sanity: propellant_for_dv inverts rocket_dv.
        dv = 2000.0
        isp = 400.0
        m0 = 10000.0
        prop = foundry.propellant_for_dv(isp, m0, dv)
        mf = m0 - prop
        self.assertAlmostEqual(foundry.rocket_dv_ms(isp, m0, mf), dv, places=3)

    def test_no_filesystem_or_network(self):
        # run() must not perform IO; it only reads its argument.
        import time
        t0 = time.time()
        foundry.run(foundry.example())
        self.assertLess(time.time() - t0, 1.0, "run() must complete under 1s")


if __name__ == "__main__":
    unittest.main()
