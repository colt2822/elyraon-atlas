"""Machine-readable evidence records: hashes, versions, seeds, tolerances, replay."""
import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy
import scipy

from . import VERSION

HERE = Path(__file__).parent
EQUATIONS = {
    "doppler": "D = gamma (1 - beta.n); I' dOmega' = D^2 I dOmega",
    "aberration": "n' = [n + (gamma-1)(n.bhat)bhat - gamma beta] / D",
    "force_rest": "F' = (A/c) int I' |n'.N| [alpha n' + 2(1-alpha)(n'.N)N] dOmega'",
    "motion": "a = F'_par/(m gamma^3) + F'_perp/(m gamma^2) - mu r / |r|^3",
    "thermal": "2 eps sigma A T^4 = alpha int I' |n'.N| A dOmega'",
    "disk": "B = L / (4 pi^2 R^2); half-angle asin(R/r)",
}
MODEL_VERSION = "sr-disk-mirror/newtonian-gravity 1"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def input_hash(inputs):
    return sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode())


def code_hashes():
    files = sorted(HERE.glob("*.py")) + sorted((HERE / "data").iterdir())
    return {str(f.relative_to(HERE)): sha256(f.read_bytes()) for f in files}


def record(name, inputs, results, verdicts, *, replay, tolerances=None, seeds=None):
    return dict(
        claim=name, inputs=inputs, input_sha256=input_hash(inputs), model_version=MODEL_VERSION,
        equations=EQUATIONS, evidence_version=VERSION, code_sha256=code_hashes(),
        dependencies=dict(python=platform.python_version(), numpy=numpy.__version__, scipy=scipy.__version__),
        tolerances=tolerances or {}, seeds=seeds or [], results=results,
        verdicts={a: str(v.value) for a, v in verdicts.items()}, replay=replay,
        created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def write(path, rec):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=1, sort_keys=True, allow_nan=False, default=float) + "\n")
    return path
