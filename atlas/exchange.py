"""X1 - Local versioned Git data pack catalog and curator CLI.

Embedded JSON data only. No git, network, filesystem-path or ``eval`` access is
ever performed from pack data. Permissions that would require isolation
(executable, scripts, native, network) are denied unconditionally.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

__all__ = [
    "ExchangeError", "ManifestError", "DependencyError", "PermissionError_",
    "ReviewError", "LockError", "NotFound", "DENIED_KINDS",
    "parse_semver", "compatible", "sha256_json", "verify_sha256",
    "validate_manifest", "Manifest", "load_crew_profiles", "crew_fixture",
    "PackStore", "Catalog", "ScenarioLock", "CuratorCLI", "main", "SCHEMA",
]

SCHEMA = "x1.exchange.manifest/1"
DENIED_KINDS = ("executable", "scripts", "native", "network")
STATES = ("pending", "approved", "quarantined", "revoked")
DEFAULT_LICENSE = "public-domain"
SAFETY_NOTE = (
    "Data-only packs. Executable, script, native and network permissions are "
    "denied unconditionally until an isolation sandbox exists."
)

_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
                     r"(?:-([0-9A-Za-z.-]+))?$")


class ExchangeError(Exception):
    pass


class ManifestError(ExchangeError):
    pass


class DependencyError(ExchangeError):
    pass


class PermissionError_(ExchangeError):
    pass


class ReviewError(ExchangeError):
    pass


class LockError(ExchangeError):
    pass


class NotFound(ExchangeError):
    pass


# --------------------------------------------------------------------------- #
# Versioning and hashing
# --------------------------------------------------------------------------- #
def parse_semver(text: str) -> Tuple[int, int, int]:
    m = _SEMVER.match(str(text or "").strip())
    if not m:
        raise ManifestError("invalid semver: %r" % (text,))
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def compatible(version: str, constraint: str) -> bool:
    """Caret-style constraint. Exact match is also accepted."""
    major, minor, patch = parse_semver(version)
    c = str(constraint).strip()
    if c.startswith("^"):
        cmaj, cmin, cpat = parse_semver(c[1:])
        if cmaj != 0 or cmin != 0:
            return major == cmaj and (minor, patch) >= (cmin, cpat) and (
                cmaj != 0 or minor == cmin)
        return (major, minor, patch) == (0, 0, 0) or (
            major == 0 and minor == cmin and patch >= cpat)
    if c.startswith("="):
        return tuple(parse_semver(c[1:])) == (major, minor, patch)
    return tuple(parse_semver(c)) == (major, minor, patch)


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True)


def sha256_json(obj: Any) -> str:
    return hashlib.sha256(_canonical(obj).encode("utf-8")).hexdigest()


def verify_sha256(obj: Any, expected: str) -> bool:
    return sha256_json(obj) == str(expected or "").strip().lower()


# --------------------------------------------------------------------------- #
# Manifest
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Manifest:
    id: str
    version: str
    kind: str
    units: Dict[str, Any]
    license: str
    attribution: str
    provenance: str
    dependencies: Tuple[Tuple[str, str], ...] = ()
    permissions: Dict[str, bool] = field(default_factory=dict)
    test_fixture: Dict[str, Any] = field(default_factory=dict)
    api_compatibility: str = "^1.0.0"
    description: str = ""
    data: Any = None
    sha256: str = ""
    schema: str = SCHEMA

    def to_json(self) -> Dict[str, Any]:
        return {
            "schema": SCHEMA,
            "id": self.id,
            "version": self.version,
            "kind": self.kind,
            "api_compatibility": self.api_compatibility,
            "units": dict(self.units),
            "license": self.license,
            "attribution": self.attribution,
            "provenance": self.provenance,
            "dependencies": [{"id": i, "constraint": c}
                             for i, c in self.dependencies],
            "permissions": dict(self.permissions),
            "test_fixture": self.test_fixture,
            "description": self.description,
            "data": self.data,
        }

    def digest(self) -> str:
        body = self.to_json()
        body.pop("sha256", None)
        return sha256_json(body)


def _require_str(doc: Dict[str, Any], key: str) -> str:
    val = doc.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ManifestError("manifest field %r must be a non-empty string" % key)
    return val.strip()


def _check_no_paths(obj: Any, where: str = "data") -> None:
    """Reject anything that looks like a filesystem path or code payload."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            _check_no_paths(v, "%s.%s" % (where, k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _check_no_paths(v, "%s[%d]" % (where, i))
    elif isinstance(obj, str):
        s = obj
        if "\x00" in s:
            raise ManifestError("%s contains NUL byte" % where)
        if s.startswith(("~", "./", "../", "/")):
            raise ManifestError("%s looks like a file path: %r" % (where, s))
        if re.search(r"(^|/)\.\.(/|$)", s):
            raise ManifestError("%s contains path traversal: %r" % (where, s))
        low = s.lower()
        for token in ("eval(", "exec(", "__import__", "subprocess", "os.system",
                      "socket", "http://", "https://", "git@", "requests."):
            if token in low:
                raise ManifestError("%s contains forbidden token %r in %r"
                                    % (where, token, s))


def validate_manifest(doc: Any) -> Manifest:
    if isinstance(doc, str):
        doc = json.loads(doc)
    if not isinstance(doc, dict):
        raise ManifestError("manifest must be a JSON object")

    schema = doc.get("schema", SCHEMA)
    if schema != SCHEMA:
        raise ManifestError("unsupported schema: %r" % (schema,))

    pack_id = _require_str(doc, "id")
    if not re.match(r"^[a-z0-9][a-z0-9._-]{1,63}$", pack_id):
        raise ManifestError("invalid pack id: %r" % (pack_id,))

    version = _require_str(doc, "version")
    parse_semver(version)
    kind = _require_str(doc, "kind")
    if kind not in ("crew", "components"):
        raise ManifestError("kind must be 'crew' or 'components'")

    api = str(doc.get("api_compatibility", "^1.0.0"))
    parse_semver(api.lstrip("^="))

    units = doc.get("units")
    if not isinstance(units, dict) or not units:
        raise ManifestError("units must be a non-empty object")
    for k in ("unit", "support", "daily"):
        for name, val in units.items():
            if not isinstance(val, dict):
                raise ManifestError("unit %r must be an object" % name)
            if k not in val:
                raise ManifestError("unit %r missing %r" % (name, k))
            if not isinstance(val[k], (int, float)) or isinstance(val[k], bool):
                raise ManifestError("unit %r.%s must be numeric" % (name, k))
            if val[k] < 0:
                raise ManifestError("unit %r.%s must be >= 0" % (name, k))

    license_ = _require_str(doc, "license")
    attribution = _require_str(doc, "attribution")
    provenance = _require_str(doc, "provenance")

    deps_raw = doc.get("dependencies") or []
    if not isinstance(deps_raw, list):
        raise ManifestError("dependencies must be a list")
    deps: List[Tuple[str, str]] = []
    for entry in deps_raw:
        if not isinstance(entry, dict):
            raise ManifestError("dependency entry must be an object")
        did = _require_str(entry, "id")
        con = _require_str(entry, "constraint")
        parse_semver(con.lstrip("^="))
        if did == pack_id:
            raise DependencyError("self dependency on %r" % (did,))
        deps.append((did, con))
    if len({d[0] for d in deps}) != len(deps):
        raise DependencyError("duplicate dependency ids")

    perms_raw = doc.get("permissions") or {}
    if not isinstance(perms_raw, dict):
        raise ManifestError("permissions must be an object")
    perms: Dict[str, bool] = {}
    for key, val in perms_raw.items():
        if not isinstance(val, bool):
            raise ManifestError("permission %r must be boolean" % (key,))
        if key in DENIED_KINDS and val:
            raise PermissionError_(
                "permission %r is denied unconditionally until isolation "
                "exists" % (key,))
        perms[key] = val
    for key in DENIED_KINDS:
        perms[key] = False

    fixture = doc.get("test_fixture") or {}
    if not isinstance(fixture, dict):
        raise ManifestError("test_fixture must be an object")
    data = doc.get("data", {})

    _check_no_paths(units, "units")
    _check_no_paths(fixture, "test_fixture")
    _check_no_paths(data, "data")
    _check_no_paths(attribution, "attribution")
    _check_no_paths(provenance, "provenance")

    manifest = Manifest(
        id=pack_id, version=version, kind=kind, units=units,
        license=license_, attribution=attribution, provenance=provenance,
        dependencies=tuple(deps), permissions=perms, test_fixture=fixture,
        api_compatibility=api, description=str(doc.get("description", "")),
        data=data,
    )
    digest = manifest.digest()
    declared = doc.get("sha256")
    if isinstance(declared, str) and declared:
        if not verify_sha256(manifest.to_json(), declared):
            raise ManifestError("sha256 mismatch for %s@%s" % (pack_id, version))
    return Manifest(**{**manifest.__dict__, "sha256": digest})


# --------------------------------------------------------------------------- #
# Real mass calculations (fixture validation)
# --------------------------------------------------------------------------- #
def load_crew_profiles(path: str = "web/crew.json") -> Dict[str, Dict[str, float]]:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def crew_fixture(profiles: Dict[str, Dict[str, float]], counts: Dict[str, int],
                 days: int) -> Dict[str, float]:
    """Compute crew mass: unit + support, plus daily consumables * days."""
    masses: Dict[str, float] = {}
    daily: Dict[str, float] = {}
    for role, n in counts.items():
        if role not in profiles:
            raise ManifestError("unknown crew role: %r" % (role,))
        if not isinstance(n, int) or n < 0:
            raise ManifestError("bad crew count for %r" % (role,))
        p = profiles[role]
        masses[role] = round(float(n) * (p["unit"] + p["support"]), 6)
        daily[role] = round(float(n) * p["daily"], 6)
    total = round(sum(masses.values()), 6)
    consumed = round(sum(daily.values()) * max(days, 0), 6)
    return {
        "per_role_mass": masses,
        "per_role_daily": daily,
        "dry_mass": total,
        "consumables": consumed,
        "days": days,
        "wet_mass": round(total + consumed, 6),
    }


def run_fixture(manifest: Manifest,
                profiles: Optional[Dict[str, Dict[str, float]]] = None) -> Dict[str, Any]:
    """Execute the embedded fixture and compare against declared results."""
    fx = manifest.test_fixture
    if manifest.kind != "crew":
        raise ManifestError("fixture runner supports crew packs only")
    if profiles is None:
        profiles = load_crew_profiles()
    counts = fx.get("crew")
    if not isinstance(counts, dict) or not counts:
        raise ManifestError("test_fixture.crew must be a non-empty object")
    days = fx.get("days", 0)
    if not isinstance(days, int) or days < 0:
        raise ManifestError("test_fixture.days must be a non-negative int")
    expect = fx.get("expected")
    if not isinstance(expect, dict):
        raise ManifestError("test_fixture.expected must be an object")

    for role, c in counts.items():
        if role not in profiles:
            raise ManifestError("fixture role %r missing from web/crew.json" % (role,))
        prof = profiles[role]
        for key in ("unit", "support", "daily"):
            if key not in prof:
                raise ManifestError("profile %r missing %r" % (role, key))

    result = crew_fixture(profiles, counts, days)
    if sha256_json(result) != sha256_json(expect):
        raise ManifestError(
            "fixture mismatch for %s: computed=%s expected=%s"
            % (manifest.id, _canonical(result), _canonical(expect)))
    return result


# --------------------------------------------------------------------------- #
# Store / catalog
# --------------------------------------------------------------------------- #
class PackStore:
    """In-memory catalog. Versions are immutable once inserted."""

    def __init__(self) -> None:
        self._packs: Dict[str, Dict[str, Manifest]] = {}
        self._state: Dict[Tuple[str, str], str] = {}
        self._reviews: List[Dict[str, Any]] = []
        self._quarantine: Dict[Tuple[str, str], str] = {}

    # -- insertion -------------------------------------------------------- #
    def insert(self, doc: Any) -> Manifest:
        manifest = validate_manifest(doc)
        versions = self._packs.setdefault(manifest.id, {})
        if manifest.version in versions:
            existing = versions[manifest.version]
            if existing.sha256 != manifest.sha256:
                raise ManifestError(
                    "immutable version %s@%s already exists with different "
                    "content" % (manifest.id, manifest.version))
            return existing
        versions[manifest.version] = manifest
        self._state[(manifest.id, manifest.version)] = "pending"
        return manifest

    def versions(self, pack_id: str) -> List[str]:
        if pack_id not in self._packs:
            raise NotFound("unknown pack %r" % (pack_id,))
        return sorted(self._packs[pack_id], key=parse_semver)

    def get(self, pack_id: str, version: str) -> Manifest:
        try:
            return self._packs[pack_id][version]
        except KeyError:
            raise NotFound("pack not found: %s@%s" % (pack_id, version))

    def latest(self, pack_id: str) -> Manifest:
        return self.get(pack_id, self.versions(pack_id)[-1])

    def all_packs(self) -> Dict[str, List[str]]:
        return {pid: self.versions(pid) for pid in sorted(self._packs)}

    # -- dependency resolution -------------------------------------------- #
    def resolve(self, pack_id: str, version: str) -> List[Manifest]:
        order: List[Manifest] = []
        seen: Dict[Tuple[str, str], str] = {}
        stack: List[Tuple[str, str]] = []

        def visit(pid: str, ver: str) -> None:
            key = (pid, ver)
            if seen.get(key) == "done":
                return
            if seen.get(key) == "active":
                cycle = [p for p, _ in stack] + [pid]
                raise DependencyError("dependency cycle: %s"
                                      % " -> ".join(cycle))
            manifest = self.get(pid, ver)
            seen[key] = "active"
            stack.append(key)
            for dep_id, constraint in manifest.dependencies:
                try:
                    candidates = self.versions(dep_id)
                except NotFound:
                    raise DependencyError(
                        "missing dependency %r required by %s@%s"
                        % (dep_id, pid, ver))
                ok = [v for v in candidates if compatible(v, constraint)]
                if not ok:
                    raise DependencyError(
                        "no version of %r satisfies %r (have %s)"
                        % (dep_id, constraint, ", ".join(candidates) or "none"))
                visit(dep_id, ok[-1])
            stack.pop()
            seen[key] = "done"
            order.append(manifest)

        visit(pack_id, version)
        return order

    # -- review workflow --------------------------------------------------- #
    def state(self, pack_id: str, version: str) -> str:
        self.get(pack_id, version)
        return self._state[(pack_id, version)]

    def record(self, pack_id: str, version: str, action: str,
               actor: str, reason: str = "") -> Dict[str, Any]:
        entry = {"pack": pack_id, "version": version, "action": action,
                 "actor": actor, "reason": reason,
                 "digest": self.get(pack_id, version).sha256}
        self._reviews.append(entry)
        return entry

    def approve(self, pack_id: str, version: str, actor: str,
                reason: str = "") -> Manifest:
        manifest = self.get(pack_id, version)
        self._state[(pack_id, version)] = "approved"
        self._quarantine.pop((pack_id, version), None)
        self.record(pack_id, version, "approved", actor, reason)
        return manifest

    def quarantine(self, pack_id: str, version: str, actor: str,
                   reason: str) -> Manifest:
        manifest = self.get(pack_id, version)
        if not reason.strip():
            raise ReviewError("quarantine requires a reason")
        self._state[(pack_id, version)] = "quarantined"
        self._quarantine[(pack_id, version)] = reason
        self.record(pack_id, version, "quarantined", actor, reason)
        return manifest

    def revoke(self, pack_id: str, version: str, actor: str,
               reason: str) -> Manifest:
        manifest = self.get(pack_id, version)
        self._state[(pack_id, version)] = "revoked"
        self.record(pack_id, version, "revoked", actor, reason)
        return manifest

    def appeal(self, pack_id: str, version: str, actor: str,
               reason: str) -> Dict[str, Any]:
        """An appeal records intent only; it never re-enables a pack."""
        self.get(pack_id, version)
        cur = self._state[(pack_id, version)]
        entry = self.record(pack_id, version, "appeal", actor, reason)
        entry["state_before"] = cur
        entry["state_after"] = cur
        return entry

    def reviews(self) -> List[Dict[str, Any]]:
        return list(self._reviews)

    # -- diff / rollback ---------------------------------------------------- #
    def diff(self, pack_id: str, v_old: str, v_new: str) -> Dict[str, Any]:
        a, b = self.get(pack_id, v_old), self.get(pack_id, v_new)
        ja, jb = a.to_json(), b.to_json()
        changed = sorted(k for k in set(ja) | set(jb)
                         if k != "sha256" and ja.get(k) != jb.get(k))
        return {
            "pack": pack_id, "from": v_old, "to": v_new,
            "changed_fields": changed,
            "units_added": sorted(set(jb["units"]) - set(ja["units"])),
            "units_removed": sorted(set(ja["units"]) - set(jb["units"])),
            "sha256_from": a.sha256, "sha256_to": b.sha256,
            "changed": bool(changed),
        }

    def rollback(self, pack_id: str, to_version: str, actor: str) -> str:
        """Returns the current approved version to pin instead of mutating."""
        self.get(pack_id, to_version)
        cur = self.current(pack_id)
        self.record(pack_id, to_version, "rollback", actor,
                    "rollback from %s" % (cur or "none"))
        return to_version

    def current(self, pack_id: str) -> Optional[str]:
        if pack_id not in self._packs:
            raise NotFound("unknown pack %r" % (pack_id,))
        approved = [v for v in self.versions(pack_id)
                    if self._state[(pack_id, v)] == "approved"]
        return approved[-1] if approved else None


Catalog = PackStore


# --------------------------------------------------------------------------- #
# Scenario lock / recovery
# --------------------------------------------------------------------------- #
class ScenarioLock:
    """Pins an immutable set of pack versions with verified digests."""

    def __init__(self, store: PackStore, entries: Dict[str, Dict[str, str]],
                 scenario: str = "default") -> None:
        self.store = store
        self.scenario = scenario
        self.entries = {k: dict(v) for k, v in entries.items()}

    @classmethod
    def build(cls, store: PackStore, scenario: str,
              pins: Dict[str, str]) -> "ScenarioLock":
        entries: Dict[str, Dict[str, str]] = {}
        for pack_id, version in pins.items():
            m = store.get(pack_id, version)
            for dep in store.resolve(pack_id, version):
                prev = entries.get(dep.id)
                if prev and prev["version"] != dep.version:
                    raise LockError(
                        "conflicting versions for %r in scenario %r"
                        % (dep.id, scenario))
                entries[dep.id] = {"version": dep.version,
                                   "sha256": dep.sha256}
            entries.setdefault(pack_id, {"version": m.version,
                                         "sha256": m.sha256})
        return cls(store, entries, scenario)

    def to_json(self) -> Dict[str, Any]:
        return {"schema": "x1.exchange.lock/1", "scenario": self.scenario,
                "packs": dict(sorted(self.entries.items())),
                "sha256": sha256_json({"scenario": self.scenario,
                                       "packs": dict(sorted(self.entries.items()))})}

    def verify(self) -> Dict[str, Any]:
        """Verify every pinned digest still matches the store."""
        problems: List[str] = []
        for pack_id, entry in sorted(self.entries.items()):
            try:
                m = self.store.get(pack_id, entry["version"])
            except NotFound:
                problems.append("missing: %s@%s" % (pack_id, entry["version"]))
                continue
            if m.sha256 != entry["sha256"]:
                problems.append("altered: %s@%s" % (pack_id, entry["version"]))
        if problems:
            raise LockError("lock %r invalid: %s"
                            % (self.scenario, "; ".join(problems)))
        return {"scenario": self.scenario, "ok": True,
                "packs": {p: e["version"] for p, e in self.entries.items()}}

    def recover(self, available: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
        """Restore missing/altered packs from a trusted snapshot, then verify."""
        available = available or {}
        for pack_id, entry in list(self.entries.items()):
            try:
                m = self.store.get(pack_id, entry["version"])
                healthy = m.sha256 == entry["sha256"]
            except NotFound:
                healthy = False
            if healthy:
                continue
            doc = available.get(pack_id)
            if doc is None:
                raise LockError("cannot recover %s@%s: no trusted source"
                                % (pack_id, entry["version"]))
            manifest = validate_manifest(doc)
            if manifest.sha256 != entry["sha256"]:
                raise LockError("recovery source for %s does not match pinned "
                                "digest" % (pack_id,))
            self.store._packs.setdefault(pack_id, {})[entry["version"]] = manifest
            self.store._state.setdefault((pack_id, entry["version"]), "approved")
        self.verify()
        return {p: e["version"] for p, e in self.entries.items()}


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
EXAMPLE_CREW_PACK: Dict[str, Any] = {
    "schema": SCHEMA,
    "id": "crew-explorers",
    "version": "1.0.0",
    "kind": "crew",
    "api_compatibility": "^1.0.0",
    "description": "Baseline explorer crew manifest matching web/crew.json.",
    "units": {"Human": {"unit": 90, "support": 450, "daily": 4},
              "Robot": {"unit": 180, "support": 35, "daily": 0.1},
              "Probe": {"unit": 25, "support": 5, "daily": 0}},
    "license": "public-domain",
    "attribution": "Atlas crew baseline",
    "provenance": "derived from web/crew.json",
    "dependencies": [],
    "permissions": {"executable": False, "scripts": False,
                    "native": False, "network": False},
    "test_fixture": {},
    "data": {"notes": SAFETY_NOTE},
}

EXAMPLE_COMPONENT_PACK: Dict[str, Any] = {
    "schema": SCHEMA,
    "id": "components-baseline",
    "version": "1.0.0",
    "kind": "components",
    "api_compatibility": "^1.0.0",
    "description": "Reference component masses consumed by crew packs.",
    "units": {"Habitat": {"unit": 1200, "support": 200, "daily": 0.5},
              "Lab": {"unit": 800, "support": 120, "daily": 0.2}},
    "license": "public-domain",
    "attribution": "Atlas component baseline",
    "provenance": "local embedding",
    "dependencies": [],
    "permissions": {"executable": False, "scripts": False,
                    "native": False, "network": False},
    "test_fixture": {},
    "data": {"notes": SAFETY_NOTE},
}


def example_crew_pack_manifest() -> Dict[str, Any]:
    profiles = load_crew_profiles()
    counts = {"Human": 6, "Robot": 2, "Probe": 4}
    doc = dict(EXAMPLE_CREW_PACK)
    doc["test_fixture"] = {
        "crew": counts,
        "days": 30,
        "expected": crew_fixture(profiles, counts, 30),
    }
    doc["dependencies"] = [{"id": "components-baseline", "constraint": "^1.0.0"}]
    doc["data"] = {"notes": SAFETY_NOTE, "scenario": "explorers-30d"}
    doc.pop("sha256", None)
    m = validate_manifest(doc)
    doc["sha256"] = m.sha256
    return doc


def default_store() -> PackStore:
    store = PackStore()
    store.insert(EXAMPLE_COMPONENT_PACK)
    store.insert(example_crew_pack_manifest())
    return store


class CuratorCLI:
    def __init__(self, store: Optional[PackStore] = None) -> None:
        self.store = store or default_store()

    def run(self, argv: Iterable[str]) -> Dict[str, Any]:
        args = list(argv)
        if not args:
            return {"commands": ["list", "show", "validate", "test",
                                 "resolve", "review", "lock", "diff",
                                 "rollback", "recover"]}
        cmd, rest = args[0], args[1:]
        if cmd == "list":
            return self.store.all_packs()
        if cmd == "show":
            m = self.store.get(rest[0], rest[1])
            return m.to_json()
        if cmd == "validate":
            m = validate_manifest(json.loads(rest[0]))
            return {"ok": True, "id": m.id, "version": m.version,
                    "sha256": m.sha256}
        if cmd == "test":
            m = self.store.get(rest[0], rest[1])
            return {"ok": True, "result": run_fixture(m)}
        if cmd == "resolve":
            return {"order": ["%s@%s" % (m.id, m.version)
                              for m in self.store.resolve(rest[0], rest[1])]}
        if cmd == "review":
            action, pack_id, version, actor = rest[0], rest[1], rest[2], rest[3]
            reason = rest[4] if len(rest) > 4 else ""
            if action == "approve":
                self.store.approve(pack_id, version, actor, reason)
            elif action == "quarantine":
                self.store.quarantine(pack_id, version, actor, reason)
            elif action == "revoke":
                self.store.revoke(pack_id, version, actor, reason)
            elif action == "appeal":
                return self.store.appeal(pack_id, version, actor, reason)
            else:
                raise ReviewError("unknown review action %r" % (action,))
            return {"state": self.store.state(pack_id, version)}
        if cmd == "lock":
            pins = dict(kv.split("@", 1) for kv in rest[1:])
            lock = ScenarioLock.build(self.store, rest[0], pins)
            return lock.verify()
        if cmd == "diff":
            return self.store.diff(rest[0], rest[1], rest[2])
        if cmd == "rollback":
            return {"pinned": self.store.rollback(rest[0], rest[1], rest[2])}
        raise ExchangeError("unknown command %r" % (cmd,))


def main(argv: Optional[List[str]] = None) -> int:
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        out = CuratorCLI().run(argv)
    except ExchangeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(out, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
