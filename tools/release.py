#!/usr/bin/env python3
"""Build and verify a deterministic, offline ATLAS source release archive.

The release is a closed allowlist: only the paths named below are considered.
Nothing is discovered by walking the checkout, so secrets, local databases,
caches, checkpoints, virtual environments and concurrent work cannot leak into
the archive by accident.  Source symlinks and existing output paths are refused.
No network, package installation or git operation is performed.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import shutil
import stat
import sys
import tarfile
from pathlib import Path
from typing import Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_ROOT = "atlas-source"
ARCHIVE_NAME = "atlas-source.tar.gz"
SUMS_NAME = "SHA256SUMS"
MANIFEST_NAME = "release-manifest.json"

DOCS = {
    "LICENSE",
    "README.md",
    "RELEASE.md",
    "ATTRIBUTION.md",
    "MODDING.md",
    "COMMUNITY.md",
    "MODS.md",
    "PROVIDERS.md",
    "ASTRA_003_AUDIT.md",
    "MATH_AUDIT.md",
    "docs/SCIENCE.md",
    "docs/images/planner.jpg",
    "docs/images/sail.jpg",
    "docs/images/solar.webp",
    "requirements.txt",
    "start.sh",
}

ATLAS_PYTHON = {
    "atlas/__init__.py",
    "atlas/benchmark.py",
    "atlas/capture.py",
    "atlas/challenges.py",
    "atlas/discovery.py",
    "atlas/interstellar.py",
    "atlas/journal.py",
    "atlas/lab.py",
    "atlas/mods.py",
    "atlas/orbit.py",
    "atlas/provider.py",
    "atlas/radiation.py",
    "atlas/rays.py",
    "atlas/research.py",
    "atlas/search.py",
    "atlas/server.py",
    "atlas/symbolic.py",
    "atlas/validation.py",
    "atlas/verify.py",
}

EVIDENCE_PYTHON = {
    "atlas/evidence/__init__.py",
    "atlas/evidence/__main__.py",
    "atlas/evidence/adversarial.py",
    "atlas/evidence/api.py",
    "atlas/evidence/constants.py",
    "atlas/evidence/kernel.py",
    "atlas/evidence/legacy.py",
    "atlas/evidence/report.py",
    "atlas/evidence/tolerances.py",
    "atlas/evidence/trajectory.py",
    "atlas/evidence/uncertainty.py",
    "atlas/evidence/units.py",
    "atlas/evidence/verdict.py",
}

EVIDENCE_DATA = {
    "atlas/evidence/data/PREREG.txt",
    "atlas/evidence/data/atlas_reports.json",
    "atlas/evidence/data/prereg_checks.py.txt",
    "atlas/evidence/data/prereg_model.py.txt",
    "atlas/evidence/data/prereg_predict.py.txt",
    "atlas/evidence/data/prereg_predictions.json",
    "atlas/evidence/data/seal.json",
    "atlas/evidence/reports/boundaries.json",
    "atlas/evidence/reports/claim_A_5.01.json",
    "atlas/evidence/reports/claim_B_5.20.json",
    "atlas/evidence/reports/claim_mission13.json",
    "atlas/evidence/reports/dimensions.json",
    "atlas/evidence/reports/external.json",
    "atlas/evidence/reports/guidance_bound.json",
    "atlas/evidence/reports/montecarlo.json",
    "atlas/evidence/reports/perturbation_budget.json",
    "atlas/evidence/reports/preregistration.json",
    "atlas/evidence/reports/reproduction.json",
    "atlas/evidence/reports/two_sided_tolerances.json",
}

ASTRA003 = {
    "atlas/evidence/astra003/__init__.py",
    "atlas/evidence/astra003/gaps.py",
    "atlas/evidence/astra003/guidance.py",
    "atlas/evidence/astra003/mechanisms.py",
    "atlas/evidence/astra003/optics.py",
    "atlas/evidence/astra003/system.py",
    "atlas/evidence/astra003/materials.json",
    "atlas/evidence/astra003/optics.json",
    "atlas/evidence/astra003/reports/gaps.json",
    "atlas/evidence/astra003/reports/guidance.json",
    "atlas/evidence/astra003/reports/mechanisms.json",
    "atlas/evidence/astra003/reports/system.json",
}

TESTS = {
    "tests/evidence/__init__.py",
    "tests/evidence/test_physics.py",
    "tests/evidence/test_trajectory.py",
    "tests/evidence/astra003/__init__.py",
    "tests/evidence/astra003/test_optics.py",
    "tests/test_astra_gaps.py",
    "tests/test_astra_mechanism.py",
    "tests/test_astra_review.py",
    "tests/test_capture.py",
    "tests/test_discovery.py",
    "tests/test_interstellar.py",
    "tests/test_lab.py",
    "tests/test_measured_star.py",
    "tests/test_providers.py",
    "tests/test_release.py",
    "tests/test_solar_bundle.py",
    "tests/test_subscription.py",
    "tests/test_validation.py",
    "tests/mcp.test.js",
    "tests/mod_cli.test.js",
    "tests/network_model.test.js",
    "tests/scenarios.test.js",
}

TOOLS = {
    "tools/atlas-mcp.cjs",
    "tools/atlas-mod.cjs",
    "tools/release.py",
    "tools/solar_bundle.py",
}

WEB = {
    "web/app.js",
    "web/cosmos.js",
    "web/crew.json",
    "web/crew.schema.json",
    "web/discovery.css",
    "web/discovery.html",
    "web/discovery.js",
    "web/fleet-tools.js",
    "web/flight.css",
    "web/flight.html",
    "web/flight.js",
    "web/index.html",
    "web/network-model.js",
    "web/network.css",
    "web/network.html",
    "web/network.js",
    "web/planets.json",
    "web/research.css",
    "web/research.html",
    "web/research.js",
    "web/scenarios.js",
    "web/solar.css",
    "web/solar.html",
    "web/solar.js",
    "web/style.css",
    "web/tracks.json",
    "web/universe.js",
    "web/textures/earth_clouds.jpg",
    "web/textures/earth_daymap.jpg",
    "web/textures/earth_nightmap.jpg",
    "web/textures/jupiter.jpg",
    "web/textures/mars.jpg",
    "web/textures/mercury.jpg",
    "web/textures/neptune.jpg",
    "web/textures/pluto.jpg",
    "web/textures/saturn.jpg",
    "web/textures/saturn_ring_alpha.png",
    "web/textures/stars_milky_way.jpg",
    "web/textures/sun.jpg",
    "web/textures/uranus.jpg",
    "web/textures/venus_atmosphere.jpg",
}

WORKBENCH = {
    "WORKERS.md",
    "atlas/exchange.py",
    "atlas/foundry.py",
    "atlas/labs.py",
    "atlas/settlement.py",
    "atlas/studies.py",
    "atlas/workers.py",
    "atlas/workflow.py",
    "catalog/EXCHANGE.md",
    "catalog/crew.json",
    "requirements-test.txt",
    "tests/browser.py",
    "tests/network_browser.py",
    "tests/solar_browser.py",
    "tests/solar_bundle_browser.py",
    "tests/subscription_browser.py",
    "tests/test_exchange.py",
    "tests/test_foundry.py",
    "tests/test_labs.py",
    "tests/test_universe.py",
    "tests/test_workers.py",
    "tests/universe_browser.py",
    "tests/workbench_browser.py",
    "web/lab.css",
    "web/lab.html",
    "web/lab.js",
}

ALLOWLIST: tuple[str, ...] = tuple(
    sorted(WORKBENCH | DOCS | ATLAS_PYTHON | EVIDENCE_PYTHON | EVIDENCE_DATA | ASTRA003 | TESTS | TOOLS | WEB)
)

DENY_SUFFIXES = {
    ".db",
    ".env",
    ".jks",
    ".key",
    ".map",
    ".p12",
    ".pem",
    ".pyc",
    ".pyo",
    ".sqlite",
    ".sqlite3",
}
FORBIDDEN_PARTS = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "mission003",
    "node_modules",
    ".git",
    ".venv",
    "scratch",
}
EXCLUDED_NAMES = {
    "opus_review.md",
    "atlas_backlog.csv",
    "atlas_roadmap.md",
}
EXECUTABLE = {"start.sh"}


class ReleaseError(RuntimeError):
    """Raised when a safe deterministic release cannot be produced."""


def _parts(relative: str) -> tuple[str, ...]:
    return tuple(part for part in relative.replace("\\", "/").split("/") if part)


def _validate_path(relative: str) -> None:
    parts = _parts(relative)
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise ReleaseError(f"unsafe release path: {relative!r}")
    if any(part.startswith(".") for part in parts):
        raise ReleaseError(f"hidden release path rejected: {relative!r}")
    lowered = [part.casefold() for part in parts]
    if any(part in FORBIDDEN_PARTS for part in lowered):
        raise ReleaseError(f"forbidden path component: {relative!r}")
    if any(part.startswith("claude_") or part.startswith("opus_review") for part in lowered):
        raise ReleaseError(f"concurrent work excluded from release: {relative!r}")
    if any(part in EXCLUDED_NAMES for part in lowered):
        raise ReleaseError(f"internal scratch file excluded from release: {relative!r}")
    if any("preview" in part for part in lowered):
        raise ReleaseError(f"preview screenshot excluded from release: {relative!r}")
    if any("checkpoint" in part for part in lowered):
        raise ReleaseError(f"checkpoint excluded from release: {relative!r}")
    if Path(parts[-1]).suffix.casefold() in DENY_SUFFIXES:
        raise ReleaseError(f"sensitive file type rejected: {relative!r}")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_regular_file(source_root: Path, relative: str) -> bytes:
    _validate_path(relative)
    path = source_root.joinpath(*_parts(relative))
    try:
        info = path.lstat()
    except OSError as exc:
        raise ReleaseError(f"missing allowlisted source {relative!r}: {exc}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise ReleaseError(f"symlink source rejected: {relative!r}")
    if not stat.S_ISREG(info.st_mode):
        raise ReleaseError(f"source is not a regular file: {relative!r}")
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise ReleaseError(f"cannot resolve source {relative!r}: {exc}") from exc
    if resolved != source_root and source_root not in resolved.parents:
        raise ReleaseError(f"source escapes the checkout: {relative!r}")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ReleaseError(f"cannot read source {relative!r}: {exc}") from exc


def _build_payload(source_root: Path) -> dict[str, bytes]:
    payload: dict[str, bytes] = {}
    for relative in ALLOWLIST:
        payload[relative] = _read_regular_file(source_root, relative)
    if not payload:
        raise ReleaseError("release allowlist is empty")
    return payload


def _tar_bytes(payload: Mapping[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0, filename="") as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for relative in sorted(payload):
                data = payload[relative]
                info = tarfile.TarInfo(f"{ARCHIVE_ROOT}/{relative}")
                info.size = len(data)
                info.mtime = 0
                info.mode = 0o755 if relative in EXECUTABLE else 0o644
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.type = tarfile.REGTYPE
                tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _prepare_output(output: Path, source_root: Path) -> None:
    if output.is_symlink() or os.path.lexists(output):
        raise ReleaseError(f"output already exists (refusing to overwrite): {output}")
    if output.name.startswith("."):
        raise ReleaseError("output directory name must not be hidden")
    if output == source_root or source_root in output.parents:
        raise ReleaseError("output must not be inside the source checkout")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ReleaseError(f"cannot create output parent: {exc}") from exc
    try:
        output.mkdir()
    except FileExistsError as exc:
        raise ReleaseError(f"output already exists (refusing to overwrite): {output}") from exc
    except OSError as exc:
        raise ReleaseError(f"cannot create output directory {output}: {exc}") from exc


def build_release(
    output_dir: str | os.PathLike[str],
    *,
    source_root: str | os.PathLike[str] | None = None,
) -> Path:
    """Create a new release directory and return it. Existing paths are refused."""
    source = Path(source_root) if source_root is not None else REPO_ROOT
    if not source.is_dir():
        raise ReleaseError(f"source checkout does not exist: {source}")
    source = source.resolve()
    output = Path(output_dir).expanduser()
    if not output.is_absolute():
        output = Path.cwd() / output
    output = output.resolve(strict=False)

    payload = _build_payload(source)
    archive = _tar_bytes(payload)
    files = {relative: _sha256(payload[relative]) for relative in sorted(payload)}
    manifest = {
        "schema": "atlas.release-manifest/1",
        "algorithm": "sha256",
        "archive": {
            "name": ARCHIVE_NAME,
            "bytes": len(archive),
            "sha256": _sha256(archive),
        },
        "files": files,
        "notes": (
            "Closed allowlist. Offline source only. Includes LICENSE, "
            "ATTRIBUTION.md and MODDING.md. No databases, environments, "
            "credentials, caches, checkpoints, Claude concurrent work, "
            "mission003, .git or scratch files."
        ),
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    sums_bytes = f"{_sha256(archive)}  {ARCHIVE_NAME}\n".encode("ascii")

    _prepare_output(output, source)
    try:
        (output / ARCHIVE_NAME).write_bytes(archive)
        (output / SUMS_NAME).write_bytes(sums_bytes)
        (output / MANIFEST_NAME).write_bytes(manifest_bytes)
        for name in (ARCHIVE_NAME, SUMS_NAME, MANIFEST_NAME):
            path = output / name
            if path.is_symlink() or not path.is_file():
                raise ReleaseError(f"release output is not a regular file: {name}")
    except Exception:
        shutil.rmtree(output, ignore_errors=True)
        raise
    return output


def _archive_members(data: bytes) -> dict[str, bytes]:
    members: dict[str, bytes] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile() or member.issym() or member.islnk():
                    raise ReleaseError(f"non-regular archive member rejected: {member.name!r}")
                prefix = ARCHIVE_ROOT + "/"
                if not member.name.startswith(prefix):
                    raise ReleaseError(f"archive member outside release root: {member.name!r}")
                relative = member.name[len(prefix):]
                _validate_path(relative)
                handle = tar.extractfile(member)
                if handle is None:
                    raise ReleaseError(f"cannot read archive member: {member.name!r}")
                members[relative] = handle.read()
    except (OSError, tarfile.TarError) as exc:
        raise ReleaseError(f"invalid release archive: {exc}") from exc
    return members


def verify_release(output_dir: str | os.PathLike[str]) -> dict[str, object]:
    """Verify archive digest, manifest and every archived file."""
    output = Path(output_dir).expanduser().resolve()
    manifest_path = output / MANIFEST_NAME
    archive_path = output / ARCHIVE_NAME
    sums_path = output / SUMS_NAME
    for path in (manifest_path, archive_path, sums_path):
        if path.is_symlink() or not path.is_file():
            raise ReleaseError(f"missing regular release file: {path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError(f"invalid release manifest: {exc}") from exc
    if manifest.get("schema") != "atlas.release-manifest/1":
        raise ReleaseError("unexpected release manifest schema")
    if manifest.get("algorithm") != "sha256":
        raise ReleaseError("unexpected release digest algorithm")
    try:
        archive = archive_path.read_bytes()
    except OSError as exc:
        raise ReleaseError(f"cannot read release archive: {exc}") from exc
    digest = _sha256(archive)
    expected = manifest.get("archive", {})
    if not isinstance(expected, dict) or expected.get("sha256") != digest:
        raise ReleaseError("archive SHA-256 does not match manifest")
    if expected.get("bytes") != len(archive):
        raise ReleaseError("archive size does not match manifest")
    sums = sums_path.read_text(encoding="ascii", errors="strict").strip()
    if sums != f"{digest}  {ARCHIVE_NAME}":
        raise ReleaseError("SHA256SUMS does not match archive")
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise ReleaseError("manifest contains no files")
    members = _archive_members(archive)
    if set(members) != set(files):
        raise ReleaseError("archive members do not match manifest")
    for relative, expected_digest in files.items():
        if not isinstance(expected_digest, str) or _sha256(members[relative]) != expected_digest:
            raise ReleaseError(f"file digest mismatch: {relative}")
    return manifest


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or verify a deterministic offline ATLAS release.")
    parser.add_argument("output_dir", help="new release directory (or existing directory with --verify)")
    parser.add_argument("--verify", action="store_true", help="verify an existing release directory")
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        if args.verify:
            manifest = verify_release(args.output_dir)
            print(f"Release verified: {Path(args.output_dir).expanduser().resolve()}")
            print(f"Archive SHA-256: {manifest['archive']['sha256']}")
        else:
            output = build_release(args.output_dir)
            print(f"Built deterministic offline release: {output}")
            print(f"Archive: {output / ARCHIVE_NAME}")
            print(f"SHA manifest: {output / SUMS_NAME}")
            print(f"Details: {output / MANIFEST_NAME}")
    except ReleaseError as exc:
        print(f"release: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
