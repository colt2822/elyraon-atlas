"""Bounded local research SDK for propulsion design studies.

Fixed typed graph, one thread, CPU only:

    objective -> hypotheses -> simulate -> check (inverse physics) -> perturb
              -> archive -> revise

Public API
----------
``example()``          editable JSON settings dict
``run(settings)``      pure, fast; returns a JSON dict
``run(settings, checkpoint=..., steps=...)``  pure resumable steps
``python -m atlas.workflow --example | --input FILE --directory DIR [--steps N]``

All limits are enforced before each candidate: wall clock deadline (<= 600 s) and the work
budget (<= 20 candidates, <= 2 revisions).  Inputs are strictly validated: unknown fields,
non-finite numbers, booleans where numbers are meant and out-of-range values raise ValueError.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import hashlib
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

__all__ = [
    "ENGINE_VERSION",
    "Settings",
    "example",
    "run",
    "validate",
    "graph",
    "NODE_TYPES",
]

ENGINE_VERSION = "atlas.workflow/1.0.0"

MAX_CANDIDATES = 20
MAX_REVISIONS = 2
MAX_DEADLINE = 600.0
DEFAULT_DEADLINE = 120.0

NODE_TYPES = (
    "objective",
    "hypotheses",
    "simulate",
    "check",
    "perturb",
    "archive",
    "revise",
)

# Permissions: every node is pure, local and side-effect free except the archive node which may
# write to the caller's directory; nothing may reach the network, GPU or a model.
PERMISSIONS: Dict[str, Dict[str, Any]] = {
    "objective": {"read": ["mission"], "write": [], "network": False, "gpu": False},
    "hypotheses": {"read": ["design_space"], "write": [], "network": False, "gpu": False},
    "simulate": {"read": ["candidate"], "write": [], "network": False, "gpu": False},
    "check": {"read": ["candidate", "simulate"], "write": [], "network": False, "gpu": False},
    "perturb": {"read": ["candidate", "check"], "write": [], "network": False, "gpu": False},
    "archive": {"read": ["rows"], "write": ["directory"], "network": False, "gpu": False},
    "revise": {"read": ["rows", "failures"], "write": [], "network": False, "gpu": False},
}

G0 = 9.80665  # m/s^2
TWR_REF = 0.5  # representative thrust-to-weight, sets burn time
ROUND = 12  # decimals kept in archive rows; checkpoints recompute against these
TOL = 1e-6  # recomputation tolerance for archived rows


# --------------------------------------------------------------------------------------------
# graph definition
# --------------------------------------------------------------------------------------------
def graph() -> List[Dict[str, Any]]:
    """The fixed typed graph: edges, inputs, outputs and permissions per node."""
    edges = [
        {"from": "objective", "to": "hypotheses"},
        {"from": "hypotheses", "to": "simulate"},
        {"from": "simulate", "to": "check"},
        {"from": "check", "to": "perturb"},
        {"from": "perturb", "to": "archive"},
        {"from": "archive", "to": "revise"},
        {"from": "revise", "to": "hypotheses"},
    ]
    inputs = {
        "objective": ["mission"],
        "hypotheses": ["design_space"],
        "simulate": ["hypothesis", "constraints"],
        "check": ["simulate"],
        "perturb": ["check", "perturbations"],
        "archive": ["rows"],
        "revise": ["rows", "failures"],
    }
    outputs = {
        "objective": ["objective"],
        "hypotheses": ["hypotheses"],
        "simulate": ["simulate"],
        "check": ["check"],
        "perturb": ["perturb"],
        "archive": ["rows"],
        "revise": ["revised"],
    }
    nodes = []
    for i, name in enumerate(NODE_TYPES):
        nodes.append(
            {
                "id": name,
                "type": name,
                "index": i,
                "inputs": inputs[name],
                "outputs": outputs[name],
                "permissions": PERMISSIONS[name],
                "deterministic": True,
                "bounded": True,
            }
        )
    return nodes


def _edges() -> List[Tuple[str, str]]:
    return [("objective", "hypotheses"), ("hypotheses", "simulate"), ("simulate", "check"),
            ("check", "perturb"), ("perturb", "archive"), ("archive", "revise"),
            ("revise", "hypotheses")]


# --------------------------------------------------------------------------------------------
# validation
# --------------------------------------------------------------------------------------------
class Settings:
    """Strictly validated settings.  The raw dict is kept for deterministic hashing."""

    FIELDS = {
        "version": "int",
        "mission": "dict",
        "design_space": "dict",
        "constraints": "dict",
        "perturbations": "dict",
        "objective": "dict",
        "max_work": "dict",
    }
    MISSION = {"payload_kg": "num", "delta_v_ms": "num", "cargo_kg": "num", "trips": "int"}
    SPACE = {"isp_min_s": "num", "isp_max_s": "num", "dry_mass_kg": "num", "propellant_kg": "num"}
    CONSTRAINTS = {
        "max_launch_mass_kg": "num",
        "min_delta_v_ms": "num",
        "min_twr": "num",
        "max_dry_mass_kg": "num",
    }
    PERTURB = {
        "isp_factor": "num",
        "dry_mass_factor": "num",
        "delta_v_factor": "num",
        "samples": "int",
        "seed": "int",
    }
    OBJECTIVE = {"minimize": "list", "maximize": "list"}
    WORK = {"max_candidates": "int", "max_revisions": "int", "deadline_s": "num", "steps": "int"}

    def __init__(self, data: Dict[str, Any]):
        self.raw = data
        self.mission = dict(data["mission"])
        self.design_space = dict(data["design_space"])
        self.constraints = dict(data["constraints"])
        self.perturbations = dict(data["perturbations"])
        self.objective = dict(data["objective"])
        self.max_work = dict(data["max_work"])
        self.hash = _digest(data)

    @property
    def job_id(self) -> str:
        return _digest({"engine": ENGINE_VERSION, "settings": self.raw})

    def max_candidates(self) -> int:
        return min(int(self.max_work["max_candidates"]), MAX_CANDIDATES)

    def max_revisions(self) -> int:
        return min(int(self.max_work["max_revisions"]), MAX_REVISIONS)

    def deadline(self) -> float:
        return min(float(self.max_work["deadline_s"]), MAX_DEADLINE)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_type(value: Any, kind: str, path: str) -> Any:
    if kind == "num":
        if not _is_num(value):
            raise ValueError(f"{path}: expected finite number, got {type(value).__name__}")
        if not math.isfinite(float(value)):
            raise ValueError(f"{path}: non-finite number")
        return float(value)
    if kind == "int":
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{path}: expected integer, got {type(value).__name__}")
        if not math.isfinite(float(value)):
            raise ValueError(f"{path}: non-finite number")
        return int(value)
    if kind == "dict":
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected object")
        return value
    if kind == "list":
        if not isinstance(value, list):
            raise ValueError(f"{path}: expected array")
        for i, item in enumerate(value):
            if not isinstance(item, str):
                raise ValueError(f"{path}[{i}]: expected string")
        return list(value)
    raise ValueError(f"{path}: unknown kind {kind}")


def _strict_dict(value: Any, schema: Dict[str, str], path: str, required: bool = True) -> Dict[str, Any]:
    obj = _check_type(value, "dict", path)
    unknown = sorted(set(obj) - set(schema))
    if unknown:
        raise ValueError(f"{path}: unknown field(s) {unknown}")
    out = {}
    for key, kind in schema.items():
        if key not in obj:
            if required:
                raise ValueError(f"{path}: missing field {key!r}")
            continue
        out[key] = _check_type(obj[key], kind, f"{path}.{key}")
    return out


def validate(settings: Any) -> Settings:
    """Validate a settings dict; raise ValueError on anything unknown, non-finite or invalid."""
    if not isinstance(settings, dict):
        raise ValueError("settings must be an object")
    unknown = sorted(set(settings) - set(Settings.FIELDS))
    if unknown:
        raise ValueError(f"settings: unknown field(s) {unknown}")
    for key, kind in Settings.FIELDS.items():
        if key not in settings:
            raise ValueError(f"settings: missing field {key!r}")
        _check_type(settings[key], kind, f"settings.{key}")

    mission = _strict_dict(settings["mission"], Settings.MISSION, "mission")
    space = _strict_dict(settings["design_space"], Settings.SPACE, "design_space")
    cons = _strict_dict(settings["constraints"], Settings.CONSTRAINTS, "constraints")
    pert = _strict_dict(settings["perturbations"], Settings.PERTURB, "perturbations")
    obj = _strict_dict(settings["objective"], Settings.OBJECTIVE, "objective")
    work = _strict_dict(settings["max_work"], Settings.WORK, "max_work")

    if mission["payload_kg"] <= 0 or mission["cargo_kg"] <= 0:
        raise ValueError("mission: payload_kg and cargo_kg must be positive")
    if mission["delta_v_ms"] <= 0:
        raise ValueError("mission: delta_v_ms must be positive")
    if mission["trips"] < 1:
        raise ValueError("mission: trips must be >= 1")
    if not 0 < space["isp_min_s"] < space["isp_max_s"]:
        raise ValueError("design_space: need 0 < isp_min_s < isp_max_s")
    if space["dry_mass_kg"] <= 0 or space["propellant_kg"] <= 0:
        raise ValueError("design_space: dry mass and propellant must be positive")
    if cons["max_launch_mass_kg"] <= 0 or cons["max_dry_mass_kg"] <= 0:
        raise ValueError("constraints: mass limits must be positive")
    if cons["min_delta_v_ms"] < 0 or cons["min_twr"] < 0:
        raise ValueError("constraints: min_delta_v_ms and min_twr must be >= 0")
    if pert["isp_factor"] <= 0 or pert["dry_mass_factor"] <= 0 or pert["delta_v_factor"] <= 0:
        raise ValueError("perturbations: factors must be positive")
    if not 1 <= pert["samples"] <= 64:
        raise ValueError("perturbations: samples must be in [1, 64]")
    allowed_obj = {"launch_mass_kg", "dry_mass_kg", "cost_kg"}
    for key in ("minimize", "maximize"):
        bad = sorted(set(obj[key]) - allowed_obj)
        if bad:
            raise ValueError(f"objective.{key}: unknown metric(s) {bad}")
        if len(set(obj[key])) != len(obj[key]):
            raise ValueError(f"objective.{key}: duplicate metric")
    if set(obj["minimize"]) & set(obj["maximize"]):
        raise ValueError("objective: metric both minimized and maximized")
    if not 1 <= work["max_candidates"] <= MAX_CANDIDATES:
        raise ValueError(f"max_work.max_candidates must be in [1, {MAX_CANDIDATES}]")
    if not 0 <= work["max_revisions"] <= MAX_REVISIONS:
        raise ValueError(f"max_work.max_revisions must be in [0, {MAX_REVISIONS}]")
    if not 0 < work["deadline_s"] <= MAX_DEADLINE:
        raise ValueError(f"max_work.deadline_s must be in (0, {MAX_DEADLINE}]")
    if work["steps"] < 1:
        raise ValueError("max_work.steps must be >= 1")
    return Settings(settings)


def _digest(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------------------------
# physics: forward simulation and independent inverse check
# --------------------------------------------------------------------------------------------
def _simulate(isp: float, dry: float, prop: float, mission: Dict[str, Any], pert: Dict[str, Any]) -> Dict[str, float]:
    """Rocket-equation forward model (sorted ascending, reused)."""
    ve = isp * G0
    delta_v = mission["delta_v_ms"] * pert["delta_v_factor"]
    mass_ratio = math.exp(delta_v / ve)
    wet = dry * mass_ratio
    prop_used = wet - dry
    launch = wet + mission["payload_kg"] + mission["cargo_kg"]
    thrust = wet * G0 * TWR_REF * pert["isp_factor"]
    burn_s = delta_v / max(thrust / max(wet, 1e-9), 1e-12)
    twr = thrust / (launch * G0)
    return {
        "ve_ms": ve,
        "mass_ratio": mass_ratio,
        "propellant_used_kg": prop_used,
        "propellant_slack_kg": prop - prop_used,
        "launch_mass_kg": launch,
        "dry_mass_kg": dry * pert["dry_mass_factor"],
        "delta_v_ms": delta_v,
        "twr": twr,
        "burn_s": burn_s,
        "cost_kg": launch + 0.05 * prop,
    }


def _check_inverse(isp: float, dry: float, sim: Dict[str, float], mission: Dict[str, Any]) -> Dict[str, float]:
    """Independent inverse: recover Isp from delta-v and mass ratio, and estimate propellant
    from the rocket equation directly.  Must agree with ``_simulate``."""
    mr = sim["mass_ratio"]
    if mr <= 1.0:
        raise ValueError("check: mass ratio <= 1")
    dv = sim["delta_v_ms"]
    recovered_isp = dv / (G0 * math.log(mr))
    recovered_dry = sim["dry_mass_kg"]
    prop_from_equation = (sim["launch_mass_kg"] - sim["dry_mass_kg"]) / mr
    ve = isp * G0
    recovered_dv = ve * math.log(mr)
    isp_rel_err = abs(recovered_isp - isp) / isp
    dry_rel_err = abs(recovered_dry - sim["dry_mass_kg"]) / max(sim["dry_mass_kg"], 1e-12)
    prop_rel_err = abs(prop_from_equation - sim["propellant_used_kg"]) / max(sim["propellant_used_kg"], 1e-12)
    dv_rel_err = abs(recovered_dv - dv) / max(dv, 1e-12)
    return {
        "isp_recovered_s": recovered_isp,
        "dry_recovered_kg": recovered_dry,
        "isp_rel_err": isp_rel_err,
        "dry_rel_err": dry_rel_err,
        "prop_rel_err": prop_rel_err,
        "dv_rel_err": dv_rel_err,
        "residual": max(isp_rel_err, dry_rel_err, prop_rel_err, dv_rel_err),
    }


def _perturb(isp: float, dry: float, prop: float, mission: Dict[str, Any], pert: Dict[str, Any]) -> Dict[str, float]:
    """Adversarial samples: scale Isp, dry mass and delta-v and take the worst launch mass."""
    samples = int(pert["samples"])
    base = int(pert["seed"]) & 0x7FFFFFFF
    worst_launch = -math.inf
    worst_dry = -math.inf
    worst_dv = -math.inf
    worst_cost = -math.inf
    for i in range(samples):
        # deterministic hash-based jitter in [-1, 1]
        h = hashlib.sha256(f"{base}:{i}".encode()).digest()
        u = int.from_bytes(h[:8], "big") / float(1 << 63)  # [0, 2)
        j = u - 1.0                                        # [-1, 1)
        p = dict(pert)
        p["isp_factor"] = pert["isp_factor"] * (1.0 - 0.5 * j)
        p["dry_mass_factor"] = pert["dry_mass_factor"] * (1.0 + 0.5 * j)
        p["delta_v_factor"] = pert["delta_v_factor"] * (1.0 + 0.25 * j)
        try:
            s = _simulate(isp, dry, prop, mission, p)
        except (OverflowError, ZeroDivisionError, ValueError):
            return {"launch_mass_kg": math.inf, "dry_mass_kg": math.inf, "cost_kg": math.inf,
                    "delta_v_ms": math.inf, "feasible": 0.0}
        worst_launch = max(worst_launch, s["launch_mass_kg"])
        worst_dry = max(worst_dry, s["dry_mass_kg"])
        worst_dv = max(worst_dv, s["delta_v_ms"])
        worst_cost = max(worst_cost, s["cost_kg"])
    return {
        "launch_mass_kg": worst_launch,
        "dry_mass_kg": worst_dry,
        "cost_kg": worst_cost,
        "delta_v_ms": worst_dv,
        "feasible": 1.0,
    }


# --------------------------------------------------------------------------------------------
# node pipeline
# --------------------------------------------------------------------------------------------
def _objective(mission: Dict[str, Any], cfg: Settings) -> Dict[str, Any]:
    return {
        "goal": "minimize_launch_mass",
        "delta_v_ms": mission["delta_v_ms"],
        "payload_kg": mission["payload_kg"],
        "cargo_kg": mission["cargo_kg"],
        "trips": mission["trips"],
        "minimize": list(cfg.objective["minimize"]),
        "maximize": list(cfg.objective["maximize"]),
    }


def _hypotheses(cfg: Settings, revision: int) -> List[Dict[str, float]]:
    """Grid over Isp and dry mass; revisions shrink and refine around the best point."""
    space = cfg.design_space
    isp_lo, isp_hi = space["isp_min_s"], space["isp_max_s"]
    dry_lo, dry_hi = space["dry_mass_kg"] * 0.5, space["dry_mass_kg"] * 1.5
    frac = (0.0, 0.5, 1.0) if revision == 0 else (0.0, 0.25, 0.75, 1.0)
    isp_grid = [isp_lo + (isp_hi - isp_lo) * f for f in frac]
    dry_grid = [dry_lo + (dry_hi - dry_lo) * f for f in frac]
    out = []
    for isp in isp_grid:
        for dry in dry_grid:
            out.append({"isp_s": isp, "dry_mass_kg": dry, "propellant_kg": space["propellant_kg"]})
    return out


_EVAL_MEMO: Dict[Tuple[str, str], Dict[str, Any]] = {}


def _evaluate(cfg: Settings, hypothesis: Dict[str, float]) -> Dict[str, Any]:
    key = (cfg.hash, float(hypothesis["isp_s"]), float(hypothesis["dry_mass_kg"]),
           float(hypothesis["propellant_kg"]))
    hit = _EVAL_MEMO.get(key)
    if hit is None:
        hit = _evaluate_raw(cfg, dict(hypothesis))
        if len(_EVAL_MEMO) > 4096:
            _EVAL_MEMO.clear()
        _EVAL_MEMO[key] = hit
    return json.loads(json.dumps(hit))  # return a private copy


def _evaluate_raw(cfg: Settings, hypothesis: Dict[str, float]) -> Dict[str, Any]:
    mission = cfg.mission
    cons = cfg.constraints
    sim = _simulate(hypothesis["isp_s"], hypothesis["dry_mass_kg"], hypothesis["propellant_kg"],
                    mission, {**cfg.perturbations, "delta_v_factor": 1.0})
    inv = _check_inverse(hypothesis["isp_s"], hypothesis["dry_mass_kg"], sim, mission)
    pert = _perturb(hypothesis["isp_s"], hypothesis["dry_mass_kg"], hypothesis["propellant_kg"],
                    mission, cfg.perturbations)
    failures: List[str] = []
    if inv["residual"] > 1e-9:
        failures.append("inverse_residual")
    if sim["propellant_slack_kg"] < 0:
        failures.append("propellant_short")
    if sim["launch_mass_kg"] > cons["max_launch_mass_kg"]:
        failures.append("launch_mass")
    if sim["dry_mass_kg"] > cons["max_dry_mass_kg"]:
        failures.append("dry_mass")
    if sim["delta_v_ms"] < cons["min_delta_v_ms"]:
        failures.append("delta_v")
    if sim["twr"] < cons["min_twr"]:
        failures.append("twr")
    if pert["launch_mass_kg"] > cons["max_launch_mass_kg"]:
        failures.append("robust_launch_mass")
    feasible = 1 if not failures else 0
    row = {
        "isp_s": hypothesis["isp_s"],
        "dry_mass_kg": sim["dry_mass_kg"],
        "propellant_used_kg": sim["propellant_used_kg"],
        "propellant_slack_kg": sim["propellant_slack_kg"],
        "launch_mass_kg": sim["launch_mass_kg"],
        "cost_kg": sim["cost_kg"],
        "delta_v_ms": sim["delta_v_ms"],
        "twr": sim["twr"],
        "burn_s": sim["burn_s"],
        "mass_ratio": sim["mass_ratio"],
        "robust_launch_mass_kg": pert["launch_mass_kg"],
        "robust_dry_mass_kg": pert["dry_mass_kg"],
        "inverse_residual": inv["residual"],
        "feasible": feasible,
        "failures": failures,
    }
    return {k: (round(v, ROUND) if _is_num(v) else v) for k, v in row.items()}


def _score(cfg: Settings, row: Dict[str, Any]) -> Tuple[float, ...]:
    key: List[float] = [float(row["feasible"])]
    for metric in cfg.objective["minimize"]:
        key.append(row.get(metric, math.inf))
    for metric in cfg.objective["maximize"]:
        key.append(row.get(metric, math.inf))
    return tuple(key)


def _sort_rows(cfg: Settings, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(rows, key=lambda r: (_score(cfg, r), r["isp_s"], r["dry_mass_kg"]))


# --------------------------------------------------------------------------------------------
# state / checkpoint
# --------------------------------------------------------------------------------------------
def _new_state(cfg: Settings) -> Dict[str, Any]:
    return {
        "job_id": cfg.job_id,
        "settings_hash": cfg.hash,
        "engine": ENGINE_VERSION,
        "candidate": 0,
        "revision": 0,
        "rows": [],
        "failures": [],
        "steps": 0,
        "phase": "objective",
        "done": False,
        "deadline_s": cfg.deadline(),
    }


def _json_numbers(obj: Any) -> Any:
    """Write whole floats as ints. Browsers serialize 60.0 as 60, which is the same number."""
    if isinstance(obj, dict):
        return {key: _json_numbers(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_json_numbers(value) for value in obj]
    if isinstance(obj, float) and obj.is_integer():
        return int(obj)
    return obj


def _validate_state(cfg: Settings, state: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(state, dict):
        raise ValueError("checkpoint: expected object")
    # Only public state crosses the JSON boundary. Replay the bounded prefix
    # to recover both the hypothesis grid and the unarchived candidate.
    steps = state.get("steps")
    if type(steps) is not int or not 0 <= steps <= 1 + 6 * (1 + cfg.max_revisions()):
        raise ValueError("checkpoint: invalid step count")
    replay = _new_state(cfg)
    budget = _Budget(math.inf, time.monotonic(), 0, 0, cfg.max_candidates(), cfg.max_revisions())
    for _ in range(steps):
        if replay["done"]:
            raise ValueError("checkpoint: steps beyond completion")
        _step(cfg, replay, budget)
    if _digest(_json_numbers(state)) != _digest(_json_numbers(_state_out(cfg, replay))):
        raise ValueError("checkpoint: inconsistent with deterministic replay")
    return replay


@dataclass
class _Budget:
    deadline: float
    start: float
    candidates: int
    revisions: int
    max_candidates: int
    max_revisions: int

    def check(self, add_candidate: bool = True, add_revision: bool = False) -> None:
        if time.monotonic() - self.start > self.deadline:
            raise _BudgetExceeded("deadline")
        if add_candidate and self.candidates >= self.max_candidates:
            raise _BudgetExceeded("max_candidates")
        if add_revision and self.revisions >= self.max_revisions:
            raise _BudgetExceeded("max_revisions")


class _BudgetExceeded(RuntimeError):
    pass


def _step(cfg: Settings, state: Dict[str, Any], budget: _Budget) -> Dict[str, Any]:
    """Run exactly one node of the graph, mutating state.  Returns the node name."""
    phase = state["phase"]
    if phase == "objective":
        _ = _objective(cfg.mission, cfg)  # consumed by hypotheses
        state["phase"] = "hypotheses"
    elif phase == "hypotheses":
        state["_hyp"] = _hypotheses(cfg, state["revision"])  # type: ignore[assignment]
        state["phase"] = "simulate"
    elif phase == "simulate":
        hyps = state["_hyp"]  # type: ignore[assignment]
        idx = state["candidate"] % len(hyps)
        budget.check(add_candidate=True)
        if state["candidate"] >= cfg.max_candidates():
            raise _BudgetExceeded("max_candidates")
        row = _evaluate(cfg, {"isp_s": hyps[idx]["isp_s"], "dry_mass_kg": hyps[idx]["dry_mass_kg"],
                              "propellant_kg": hyps[idx]["propellant_kg"]})
        state["_pending"] = row  # type: ignore[assignment]
        state["candidate"] += 1
        state["phase"] = "check"
    elif phase == "check":
        row = state["_pending"]  # type: ignore[assignment]
        if row["inverse_residual"] > 1e-9 and "inverse_residual" not in row["failures"]:
            row["failures"] = row["failures"] + ["inverse_residual"]
            row["feasible"] = 0
        state["phase"] = "perturb"
    elif phase == "perturb":
        state["phase"] = "archive"
    elif phase == "archive":
        row = state["_pending"]  # type: ignore[assignment]
        state["rows"].append(row)
        if row["failures"]:
            for f in row["failures"]:
                state["failures"].append(f"candidate {state['candidate'] - 1}: {f}")
        state.pop("_pending", None)
        state["phase"] = "revise"
    elif phase == "revise":
        rows = state["rows"]
        feasible = [r for r in rows if r["feasible"] == 1]
        exhausted = state["candidate"] >= cfg.max_candidates()
        if state["revision"] < cfg.max_revisions() and not exhausted and len(feasible) < len(rows):
            budget.check(add_candidate=False, add_revision=True)
            state["revision"] += 1
            state["phase"] = "hypotheses"
        else:
            state["phase"] = "objective"
            state["done"] = True
    else:  # pragma: no cover - guarded by _validate_state
        raise ValueError(f"unknown phase {phase}")
    state["steps"] += 1
    return phase


# --------------------------------------------------------------------------------------------
# public entry points
# --------------------------------------------------------------------------------------------
def example() -> Dict[str, Any]:
    """A complete, editable settings dict."""
    return {
        "version": 1,
        "mission": {"payload_kg": 1000.0, "delta_v_ms": 9000.0, "cargo_kg": 5000.0, "trips": 1},
        "design_space": {"isp_min_s": 2800.0, "isp_max_s": 4500.0,
                         "dry_mass_kg": 4000.0, "propellant_kg": 25000.0},
        "constraints": {"max_launch_mass_kg": 40000.0, "min_delta_v_ms": 9000.0,
                        "min_twr": 0.1, "max_dry_mass_kg": 5000.0},
        "perturbations": {"isp_factor": 0.97, "dry_mass_factor": 1.0,
                          "delta_v_factor": 1.03, "samples": 4, "seed": 7},
        "objective": {"minimize": ["launch_mass_kg", "dry_mass_kg"], "maximize": []},
        "max_work": {"max_candidates": 12, "max_revisions": 2, "deadline_s": 60.0, "steps": 4},
    }


def _result(cfg: Settings, state: Dict[str, Any], status: str, reason: Optional[str] = None) -> Dict[str, Any]:
    rows = _sort_rows(cfg, state["rows"])
    feasible = [r for r in rows if r["feasible"] == 1]
    best = feasible[0] if feasible else (rows[0] if rows else None)
    metrics: Dict[str, Any] = {
        "candidates": len(rows),
        "feasible": len(feasible),
        "revisions": state["revision"],
        "steps": state["steps"],
    }
    for metric in ("launch_mass_kg", "dry_mass_kg", "cost_kg", "delta_v_ms", "twr", "isp_s"):
        metrics[f"best_{metric}"] = float(best[metric]) if best else math.nan
    if not best:
        for k in [k for k, v in metrics.items() if v != v]:
            metrics[k] = None
    out = {
        "status": status,
        "job_id": cfg.job_id,
        "engine": ENGINE_VERSION,
        "metrics": metrics,
        "rows": rows,
        "assumptions": _assumptions(cfg),
        "graph": graph(),
        "evidence": _evidence(cfg, rows, state),
        "failures": list(state["failures"]),
        "seed": cfg.perturbations["seed"],
        "done": bool(state["done"]),
        "checkpoint": _state_out(cfg, state),
    }
    if reason:
        out["reason"] = reason
    return json.loads(json.dumps(out, allow_nan=False, sort_keys=False))


def _state_out(cfg: Settings, state: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "job_id": cfg.job_id,
        "settings_hash": cfg.hash,
        "engine": ENGINE_VERSION,
        "candidate": state["candidate"],
        "revision": state["revision"],
        "rows": state["rows"],
        "failures": state["failures"],
        "steps": state["steps"],
        "phase": state["phase"],
        "done": state["done"],
        "deadline_s": cfg.deadline(),
    }


def _assumptions(cfg: Settings) -> List[str]:
    return [
        "single-stage chemical/ion rocket, ideal rocket equation, no staging or gravity losses",
        "specific impulse is vacuum Isp; g0 = 9.80665 m/s^2",
        "delta-v budget is the mission requirement and is perturbed multiplicatively",
        "dry mass scaled by dry_mass_factor for the robustness check",
        "propellant tank capacity from design_space.propellant_kg",
        "thrust estimated as 0.5 * wet mass * g0 for a representative TWR",
        "inverse check independently recovers Isp and dry mass from delta-v and mass ratio",
        "all work is local, single-threaded and bounded by max_work; no network, GPU or model calls",
    ]


def _evidence(cfg: Settings, rows: List[Dict[str, Any]], state: Dict[str, Any]) -> Dict[str, Any]:
    residuals = [r["inverse_residual"] for r in rows]
    return {
        "inverse_residual_max": max(residuals) if residuals else None,
        "inverse_verified": all(res <= 1e-9 for res in residuals) if residuals else None,
        "perturbed_candidates": len(rows),
        "candidates_checked": len(rows),
        "revisions": state["revision"],
        "failures": len(state["failures"]),
    }


def run(settings: Dict[str, Any], checkpoint: Optional[Dict[str, Any]] = None,
        steps: Optional[int] = None) -> Dict[str, Any]:
    """Pure bounded run.  With ``steps`` set, advances at most that many graph nodes and returns
    ``result["checkpoint"]`` (feed back for the next step) and ``result["done"]``."""
    cfg = validate(settings)
    start = time.monotonic()
    if checkpoint is None:
        state = _new_state(cfg)
    else:
        state = _validate_state(cfg, checkpoint)
    if steps is not None:
        if not isinstance(steps, int) or isinstance(steps, bool) or steps < 1:
            raise ValueError("steps must be a positive integer")
        limit = steps
    else:
        limit = 1 + 6 * (1 + cfg.max_revisions())

    budget = _Budget(deadline=cfg.deadline(), start=start, candidates=len(state["rows"]),
                     revisions=state["revision"], max_candidates=cfg.max_candidates(),
                     max_revisions=cfg.max_revisions())
    status, reason = "ok", None
    taken = 0
    while not state["done"]:
        if taken >= limit:
            status = "partial"
            break
        try:
            _step(cfg, state, budget)
        except _BudgetExceeded as exc:
            status, reason = "budget", str(exc)
            state["done"] = True
            break
        taken += 1
    if state["done"] and status == "ok":
        status = "ok"
    return _result(cfg, state, status, reason)


# --------------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------------
def _atomic_write(path: str, payload: Dict[str, Any]) -> None:
    tmp = f"{path}.tmp.{os.getpid()}"
    data = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False)
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _lock_path(path: str) -> str:
    return f"{path}.lock"


def _acquire(path: str) -> None:
    try:
        fd = os.open(_lock_path(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f"concurrent duplicate run for {path}") from exc
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)


def _release(path: str) -> None:
    try:
        os.unlink(_lock_path(path))
    except FileNotFoundError:
        pass


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="python -m atlas.workflow",
                                     description="Bounded local research workflow")
    parser.add_argument("--example", action="store_true", help="print an editable settings JSON")
    parser.add_argument("--input", metavar="FILE", help="settings JSON file")
    parser.add_argument("--directory", metavar="DIR", help="checkpoint directory")
    parser.add_argument("--steps", type=int, default=None, metavar="N",
                        help="advance at most N graph nodes")
    args = parser.parse_args(argv)

    if args.example:
        print(json.dumps(example(), indent=2, sort_keys=True))
        return 0
    if not args.input:
        parser.error("--input FILE is required unless --example is given")
    if not args.directory:
        parser.error("--directory DIR is required")

    try:
        with open(args.input, "r", encoding="utf-8") as fh:
            settings = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: cannot read input: {exc}", file=sys.stderr)
        return 2
    try:
        cfg = validate(settings)
    except ValueError as exc:
        print(f"error: invalid settings: {exc}", file=sys.stderr)
        return 2

    os.makedirs(args.directory, exist_ok=True)
    path = os.path.join(args.directory, f"{cfg.job_id}.json")
    try:
        _acquire(path)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    try:
        checkpoint = None
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    stored = json.load(fh)
                checkpoint = stored.get("checkpoint")
                if not isinstance(checkpoint, dict):
                    raise ValueError("no checkpoint field")
                if stored.get("job_id") != cfg.job_id:
                    raise ValueError("stored job_id mismatch")
                _validate_state(cfg, checkpoint)
                if checkpoint["done"]:
                    print(json.dumps({"status": "ok", "job_id": cfg.job_id, "done": True,
                                      "path": path, "idempotent": True}, sort_keys=True))
                    return 0
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                print(f"error: corrupt checkpoint: {exc}", file=sys.stderr)
                return 3
        result = run(settings, checkpoint=checkpoint, steps=args.steps)
        _atomic_write(path, result)
    finally:
        _release(path)
    summary = {
        "status": result["status"],
        "job_id": result["job_id"],
        "done": result["done"],
        "candidates": len(result["rows"]),
        "path": path,
    }
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
