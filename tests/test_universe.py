import importlib
import json
import unittest

from atlas import labs, settlement, studies, workflow


class UniverseTests(unittest.TestCase):
    def test_all_boundaries(self):
        settings = workflow.example()
        expected = workflow.run(settings)
        checkpoint = None
        for n in range(1, expected["metrics"]["steps"] + 1):
            result = workflow.run(settings, checkpoint, steps=1)
            self.assertEqual(result, workflow.run(settings, steps=n))
            checkpoint = json.loads(json.dumps(result["checkpoint"]))
            self.assertEqual(workflow.run(settings, checkpoint), expected)
            with self.assertRaises(ValueError):
                workflow.run(settings, dict(checkpoint, done=not checkpoint["done"]))
        self.assertEqual(result, expected)
        self.assertEqual(n, 19)
        for changes in (dict(failures=[]), dict(candidate=0), dict(steps=10**18),
                        dict(phase="archive"), dict(_pending={}), dict(rows=checkpoint["rows"][::-1])):
            with self.assertRaises(ValueError):
                workflow.run(settings, dict(checkpoint, **changes))

    def test_settlement(self):
        settings = settlement.example()
        part = settlement.run(settings, steps=73)
        self.assertFalse(part["done"])
        cursor = json.loads(json.dumps(part["checkpoint"]))
        full = settlement.run(settings)
        self.assertEqual(full, settlement.run(settings, cursor))
        self.assertEqual(len(full["rows"]), 200)
        self.assertAlmostEqual(full["metrics"]["mass_residual_kg"], 0)
        self.assertIsNone(full["first_shortfall"])
        with self.assertRaises(ValueError):
            settlement.run(settings, dict(cursor, year=74))
        failed = settlement.run(dict(settings, outage_month=1, spare_stock_kg=0))
        self.assertEqual(failed["first_shortfall"]["dependency"], "repair spares")
        self.assertEqual(failed["first_shortfall"]["month"], 1)
        self.assertAlmostEqual(failed["metrics"]["mass_residual_kg"], 0)

    def test_orbit(self):
        base = studies.run(studies.example())
        self.assertAlmostEqual(base["metrics"]["exponent"], 1.5)
        self.assertTrue(base["metrics"]["dimensions_pass"])
        perturbed = studies.run(dict(studies.example(), holdout_scale=1.1))
        self.assertEqual(len(perturbed["counterexamples"]), 3)
        self.assertEqual(perturbed["metrics"]["coefficient"], base["metrics"]["coefficient"])

    def test_mars(self):
        base = studies.run(studies.mars_example())
        self.assertEqual(base["metrics"]["minimum_launch_kg"], 91500000)
        failed = studies.run(dict(studies.mars_example(), budget=0, annual_launch_kg=0))
        self.assertIsNone(failed["best"])
        self.assertEqual(len(failed["rows"]), 12)
        self.assertTrue(all(len(r["violations"]) == 2 for r in failed["rows"]))

    def test_lab(self):
        examples = labs.kinds(importlib.import_module)
        self.assertEqual(set(examples), set(labs.KINDS))
        for kind, settings in examples.items():
            result = labs.run(dict(kind=kind, settings=settings), importlib.import_module)
            json.dumps(result, allow_nan=False)
        with self.assertRaises(ValueError):
            labs.run(dict(kind="orbit", settings=examples["mars"]), importlib.import_module)
