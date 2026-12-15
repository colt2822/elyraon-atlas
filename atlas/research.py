import sys, os, json, subprocess, random, hashlib
from importlib.metadata import version
from pathlib import Path
from .challenges import generate
from .verify import OPS, verify, predict
from . import provider
from .provider import call

KINDS = ("hidden", "gravity", "period", "escape", "control", "noise")


def proposal_prompt(train):
    return (
        """Infer y(x) from anonymous numeric pairs. Pick three competing expressions. Each can sum either one or two distinct terms with arbitrary real coefficients fitted later by least squares. Include two-term hypotheses. Return only JSON, three distinct arrays of integer IDs, for example [[0],[2,5],[1,8]]. IDs: """
        + json.dumps(dict(enumerate(OPS)), ensure_ascii=False)
        + " Pairs: "
        + json.dumps(train)
    )


def parse_shortlist(raw):
    ids = json.loads(
        raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    )
    if (
        not isinstance(ids, list)
        or len(ids) != 3
        or any(
            not isinstance(pair, list)
            or not all(type(i) == int and 0 <= i < len(OPS) for i in pair)
            for pair in ids
        )
    ):
        raise ValueError()
    choices = [[list(OPS)[i] for i in pair] for pair in ids]
    seen = set()
    for keys in choices:
        if len(keys) not in (1, 2) or len(set(keys)) != len(keys):
            raise ValueError()
        seen.add(frozenset(keys))
    if len(seen) != 3:
        raise ValueError()
    return choices


def propose(train):
    return parse_shortlist(call(proposal_prompt(train)))


def search(train):
    result = subprocess.run(
        [sys.executable, "-I", str(Path(__file__).with_name("symbolic.py"))],
        input=json.dumps(train),
        capture_output=True,
        text=True,
        env={
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
        },
        timeout=12,
        check=True,
    )
    return json.loads(result.stdout)


def experiment(kind, seed, agent=False, frozen=None):
    train, test = generate(kind, seed)
    if set(x for x, y in train).intersection(x for x, y in test):
        raise ValueError("overlapping observations")
    proposal = frozen
    if agent:
        try:
            name = provider.provider_name()
            model = (os.getenv("ATLAS_MODEL") or provider.DEFAULT_MODELS.get(name, "")).strip()
            if not model:
                raise ValueError("unknown model")
            proposal = dict(model=model, choices=propose(train))
        except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError):
            proposal = dict(error="Provider unavailable or invalid shortlist")
    ranked = search(train)
    chosen = {"exhaustive": ranked[0]}
    if proposal and "choices" in proposal:
        allowed = [set(k) for k in proposal["choices"]]
        chosen["deepseek"] = next(c for c in ranked if set(c["terms"]) in allowed)
        pool = sorted(ranked, key=lambda c: c["terms"])
        random_set = random.Random(seed + 1).sample(pool, 3)
        chosen["random"] = next(c for c in ranked if c in random_set)
        proposal = dict(proposal, randomChoices=[c["terms"] for c in random_set])
    # Freeze every winner before evaluating any unseen observation.
    checks = {k: dict(candidate=c, **verify(c, test)) for k, c in chosen.items()}
    lo, hi = min(train + test)[0], max(train + test)[0]
    curve = [
        [x, predict(ranked[0], x)]
        for x in (lo + i * (hi - lo) / 240 for i in range(241))
    ]
    runtime = dict(
        python=sys.version.split()[0], numpy=version("numpy"), scipy=version("scipy")
    )
    return dict(
        version=2,
        runtime=runtime,
        kind=kind,
        seed=seed,
        training=train,
        holdout=test,
        ranked=ranked,
        proposal=proposal,
        checks=checks,
        curve=curve,
        digest=hashlib.sha256(json.dumps([train, test]).encode()).hexdigest(),
    )
