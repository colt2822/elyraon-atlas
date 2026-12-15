"""Local workbench adapter for the atlas.lab run (GET /lab).

Routes a strict ``{kind, settings}`` request to one allowlisted pure in-process module using
lazy imports, so nothing is loaded (or needs to exist) until a given kind is requested.
Only these modules are reachable: atlas.foundry, atlas.settlement, atlas.workflow and
atlas.studies (for the orbit and mars studies).  Each exposes ``example()`` and
``run(settings)``; mars additionally uses ``studies.mars_example()``.  No network, no GPU.
"""

import math

# kind -> dotted module.  Hidden modules such as atlas.search are never imported here.
MODULES = {
    "foundry": "atlas.foundry",
    "settlement": "atlas.settlement",
    "workflow": "atlas.workflow",
    "orbit": "atlas.studies",
    "mars": "atlas.studies",
}
KINDS = tuple(MODULES)


class LabError(ValueError):
    """Invalid lab request; the server replies 400 without a traceback."""


def _module(kind, loader):
    module = loader(MODULES[kind])
    return module


def example(kind, loader):
    """Example settings dict for ``kind`` (never mutated by callers sharing it)."""
    if not isinstance(kind, str) or kind not in MODULES:
        raise LabError("Unknown lab kind.")
    module = _module(kind, loader)
    if kind == "mars":
        return module.mars_example()
    return module.example()


def kinds(loader):
    """Example dict for every allowlisted kind; unavailable modules are skipped."""
    out = {}
    for kind in KINDS:
        try:
            out[kind] = example(kind, loader)
        except (ImportError, AttributeError):
            continue
    return out


def _plain(obj, depth=0):
    """Reject values that cannot be represented as flat JSON (NaN, inf, deep nesting)."""
    if depth > 64:
        raise LabError("Settings nested too deeply.")
    if isinstance(obj, dict):
        for key, value in obj.items():
            if not isinstance(key, str):
                raise LabError("Settings keys must be strings.")
            _plain(value, depth + 1)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            _plain(value, depth + 1)
    elif isinstance(obj, bool) or obj is None or isinstance(obj, str):
        return
    elif isinstance(obj, int):
        return
    elif isinstance(obj, float):
        if not math.isfinite(obj):
            raise LabError("Settings must be finite numbers.")
    else:
        raise LabError("Settings contain unsupported values.")


def _flat(obj):
    """JSON-safe copy (tuples become lists) so callers cannot alias module state."""
    if isinstance(obj, dict):
        return {key: _flat(value) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_flat(value) for value in obj]
    return obj


def _rows(rows):
    """Enforce uniform JSON objects for table rendering."""
    if not isinstance(rows, (list, tuple)):
        raise LabError("Result rows must be a list.")
    out = [dict(row) if isinstance(row, dict) else {"value": row} for row in rows]
    if not out:
        return out
    sizes = {len(row) for row in out}
    if len(sizes) != 1:
        raise LabError("Result rows are not uniform.")
    return [_flat(row) for row in out]


def _result(result):
    if not isinstance(result, dict):
        raise LabError("Module did not return a result object.")
    out = _flat(result)
    status = out.get("status")
    out["status"] = status if isinstance(status, str) else "ok"
    metrics = out.get("metrics")
    out["metrics"] = dict(metrics) if isinstance(metrics, dict) else {}
    assumptions = out.get("assumptions")
    out["assumptions"] = [str(a) for a in assumptions] if isinstance(assumptions, list) else []
    out["rows"] = _rows(out.get("rows", []))
    return out


def run(request, loader):
    """Dispatch one ``{kind, settings}`` request to its allowlisted module.

    ``workflow`` accepts optional ``checkpoint`` (dict from a previous step) and ``steps``
    (positive int) to advance a single candidate.  ``loader(name)`` returns a module by name.
    """
    if not isinstance(request, dict) or set(request) - {"kind", "settings", "checkpoint", "steps"}:
        raise LabError("Expected an object with kind and settings.")
    kind = request.get("kind")
    if not isinstance(kind, str) or kind not in MODULES:
        raise LabError("Unknown lab kind.")
    if "settings" not in request or not isinstance(request["settings"], dict):
        raise LabError("settings must be an object.")
    _plain(request["settings"])
    extra = set(request) - {"kind", "settings"}
    if kind in ("orbit", "mars") and request["settings"].get("study", kind) != kind:
        raise LabError("Study must match the selected kind.")
    if kind != "workflow":
        if extra:
            raise LabError("Only workflow accepts checkpoint and steps.")
        module = _module(kind, loader)
        return _result(module.run(request["settings"]))
    checkpoint = request.get("checkpoint")
    steps = request.get("steps", 1)
    if checkpoint is not None:
        if not isinstance(checkpoint, dict):
            raise LabError("checkpoint must be an object.")
        _plain(checkpoint)
    if type(steps) is not int or not 0 < steps <= 64:
        raise LabError("steps must be a positive integer.")
    module = _module(kind, loader)
    if checkpoint is None:
        result = module.run(request["settings"], steps=steps)
    else:
        result = module.run(request["settings"], checkpoint=checkpoint, steps=steps)
    out = _result(result)
    out["done"] = bool(out.get("done", False))
    checkpoint = out.get("checkpoint")
    out["checkpoint"] = dict(checkpoint) if isinstance(checkpoint, dict) else None
    return out
