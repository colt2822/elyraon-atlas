"""Persistent experiments. Replays retain the original proposal without billing."""

from .research import experiment, KINDS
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


def execute(query, data):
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
