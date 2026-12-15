from unittest import TestCase
from unittest.mock import patch
import json
from atlas.research import experiment, propose, search
from atlas.verify import verify
from atlas.symbolic import rank
from atlas.challenges import generate


class Discovery(TestCase):
    def test_motion_laws(self):
        for kind, key in [("period", "x√x"), ("gravity", "1/x²"), ("escape", "1/√x")]:
            result = experiment(kind, 42)
            self.assertEqual(result["ranked"][0]["terms"], [key])
            self.assertTrue(result["checks"]["exhaustive"]["passed"])

    def test_blind(self):
        for seed in range(12):
            train, test = generate("hidden", seed)
            ranked = rank(train)
            self.assertEqual(len(ranked), 91)
            self.assertTrue(verify(ranked[0], test)["passed"])

    def test_controls(self):
        for k in ["noise", "control"]:
            self.assertFalse(experiment(k, 22)["checks"]["exhaustive"]["passed"])

    def test_tamper(self):
        train, test = generate("hidden", 9)
        winner = rank(train)[0]
        winner["weights"][0] += 1
        self.assertFalse(verify(winner, test)["passed"])

    def test_anonymous(self):
        train, test = generate("hidden", 3)
        with patch.dict(
            "os.environ", {"ATLAS_PROVIDER": "local", "ATLAS_MODEL": "atlas-local"}
        ), patch("atlas.research.call", return_value="[[0],[1],[2]]") as call, patch(
            "atlas.research.search", wraps=search
        ) as worker:
            r = experiment("hidden", 3, True)
            worker.assert_called_once_with(train)
            prompt = call.call_args.args[0]
            self.assertTrue(prompt.endswith(json.dumps(train)))
            self.assertNotIn(str(test[0][0]), prompt)
            self.assertNotIn("hidden", prompt)
            frozen = experiment("hidden", 3, frozen=r["proposal"])
            call.assert_called_once()
            self.assertEqual(r, frozen)

    def test_invalid_shortlist(self):
        for raw in (
            "garbage",
            "[[0],[1],[1]]",
            "[[0],[1],[999]]",
            "[[false],[1],[2]]",
            "[[1,2],[2,1],[3]]",
        ):
            with patch("atlas.research.call", return_value=raw), self.assertRaises(
                ValueError
            ):
                propose([])

    def test_offline(self):
        with patch("atlas.research.call", side_effect=OSError):
            result = experiment("gravity", 1, True)
            self.assertIn("error", result["proposal"])
            self.assertTrue(result["checks"]["exhaustive"]["passed"])
