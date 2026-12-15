"""Persistent experiments. Replays retain the original proposal without billing."""

from .research import experiment, proposal_prompt, parse_shortlist, KINDS
import json, secrets


def init(query):
    query(
        "CREATE TABLE IF NOT EXISTS discovery(id INTEGER PRIMARY KEY,stamp TEXT DEFAULT CURRENT_TIMESTAMP,kind TEXT,passed INTEGER,result TEXT)"
    )


def get(query, i):
    rows = query("SELECT result,stamp FROM discovery WHERE id=?", i)
    if not rows:
        raise ValueError()
    return dict(json.loads(rows[0][0]), id=i, stamp=rows[0][1])


def record(query, result, parent=None):
    result = dict(result, parent=parent)
    i = query(
        "INSERT INTO discovery(kind,passed,result) VALUES(?,?,?)",
        result["kind"],
        result["checks"]["exhaustive"]["passed"],
        json.dumps(result, allow_nan=False),
    )
    return get(query, i)


def _run_id(value):
    if type(value) is not int or value <= 0:
        raise ValueError()
    return value


def _prepare(query, data):
    if set(data) != {"prepare"}:
        raise ValueError()
    old = get(query, _run_id(data["prepare"]))
    return dict(id=old["id"], prompt=proposal_prompt(old["training"]))


def _review(query, data):
    if set(data) != {"review", "reply", "assistant"}:
        raise ValueError()
    old = get(query, _run_id(data["review"]))
    reply, assistant = data["reply"], data["assistant"]
    if (
        type(reply) is not str
        or not 0 < len(reply) <= 2000
        or type(assistant) is not str
        or not 0 < len(assistant.strip()) <= 48
    ):
        raise ValueError()
    choices = parse_shortlist(reply)
    label = assistant.strip() + " (self-reported)"
    proposal = dict(model=label, choices=choices)
    result = experiment(old["kind"], old["seed"], frozen=proposal)
    if result["digest"] != old["digest"]:
        raise ValueError()
    result["matches"] = all(
        result[k] == old[k] for k in ("digest", "ranked")
    )
    result["manualReview"] = True
    return record(query, result, old["id"])


def execute(query, data):
    if set(data) == {"prepare"}:
        return _prepare(query, data)
    if set(data) == {"review", "reply", "assistant"}:
        return _review(query, data)
    if set(data) == {"replay"} and type(data["replay"]) is int:
        old = get(query, data["replay"])
        result = experiment(old["kind"], old["seed"], frozen=old["proposal"])
        result["matches"] = all(
            result[k] == old[k] for k in ("digest", "ranked", "checks")
        )
        return [record(query, result, old["id"])]
    kind = data.get("kind")
    agent = data.get("agent", False)
    if (
        set(data) - {"kind", "agent"}
        or type(agent) != bool
        or kind not in (*KINDS, "suite")
        or (agent and kind == "suite")
    ):
        raise ValueError()
    return [
        record(query, experiment(k, secrets.randbits(48), agent))
        for k in (KINDS if kind == "suite" else (kind,))
    ]
