#!/usr/bin/env python3
"""Build a self-contained, local-only static export of the ATLAS Solar demo.

The exporter intentionally copies a small allowlist of files from ``web/``.  It
never follows symlinks, never reads hidden files, and never talks to the
network.  The resulting directory can be served with Python's stdlib HTTP
server, for example::

    python -m http.server 8000 --bind 127.0.0.1 --directory /path/to/export
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import sys
import zipfile
from pathlib import Path
from typing import Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = REPO_ROOT / "web"
ZIP_ENTRY_ROOT = "demo"

# Source path (relative to web/) -> exported path (relative to the output dir).
# This is deliberately a closed allowlist: nothing is discovered by globbing.
EXPORT_ASSETS: Mapping[str, str] = {
    "solar.html": "index.html",
    "style.css": "style.css",
    "solar.css": "solar.css",
    "cosmos.js": "cosmos.js",
    "universe.js": "universe.js",
    "network-model.js": "network-model.js",
    "scenarios.js": "scenarios.js",
    "solar.js": "solar.js",
    "fleet-tools.js": "fleet-tools.js",
    "crew.json": "crew.json",
    "planets.json": "planets.json",
    "tracks.json": "tracks.json",
    "textures/mercury.jpg": "textures/mercury.jpg",
    "textures/venus_atmosphere.jpg": "textures/venus_atmosphere.jpg",
    "textures/earth_daymap.jpg": "textures/earth_daymap.jpg",
    "textures/earth_nightmap.jpg": "textures/earth_nightmap.jpg",
    "textures/earth_clouds.jpg": "textures/earth_clouds.jpg",
    "textures/mars.jpg": "textures/mars.jpg",
    "textures/jupiter.jpg": "textures/jupiter.jpg",
    "textures/saturn.jpg": "textures/saturn.jpg",
    "textures/saturn_ring_alpha.png": "textures/saturn_ring_alpha.png",
    "textures/uranus.jpg": "textures/uranus.jpg",
    "textures/neptune.jpg": "textures/neptune.jpg",
    "textures/pluto.jpg": "textures/pluto.jpg",
    "textures/sun.jpg": "textures/sun.jpg",
    "textures/stars_milky_way.jpg": "textures/stars_milky_way.jpg",
}

# Project-level notices copied from the repository root into every bundle/ZIP.
# These are required to travel with redistributed copies under the project
# license and third-party attribution terms.
DOCUMENTS: tuple[str, ...] = (
    "LICENSE",
    "ATTRIBUTION.md",
    "MODDING.md",
)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
DENY_SUFFIXES = {
    ".db",
    ".sqlite",
    ".sqlite3",
    ".map",
    ".pem",
    ".key",
    ".env",
    ".pyc",
    ".pyo",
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
LOCAL_JSON = ("crew.json", "planets.json", "tracks.json")

_MANIFEST_NAME = "manifest.json"
_OFFLINE_TITLE = "Not included in this offline demo"
_ASSET_ATTR = re.compile(r'\b(href|src)="([^"]*)"', re.IGNORECASE)


class BundleError(RuntimeError):
    """Raised when a safe, self-contained bundle cannot be produced."""


def _parts(relative: str) -> tuple[str, ...]:
    return tuple(part for part in relative.replace("\\", "/").split("/") if part)


def _is_hidden(relative: str) -> bool:
    return any(part.startswith(".") for part in _parts(relative))


def _validate_asset_path(relative: str) -> None:
    parts = _parts(relative)
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise BundleError(f"unsafe asset path: {relative!r}")
    if _is_hidden(relative):
        raise BundleError(f"hidden asset rejected: {relative!r}")
    lowered = [part.casefold() for part in parts]
    if any(part in FORBIDDEN_PARTS for part in lowered):
        raise BundleError(f"forbidden path component: {relative!r}")
    if any(part.startswith("claude_") or part.startswith("opus_review") for part in lowered):
        raise BundleError(f"internal concurrent work excluded from export: {relative!r}")
    if any(part in EXCLUDED_NAMES for part in lowered):
        raise BundleError(f"internal scratch file excluded from export: {relative!r}")
    if any("preview" in part for part in lowered):
        raise BundleError(f"preview screenshot excluded from export: {relative!r}")
    if any("checkpoint" in part for part in lowered):
        raise BundleError(f"checkpoint excluded from export: {relative!r}")
    suffix = Path(parts[-1]).suffix.lower()
    if suffix in DENY_SUFFIXES:
        raise BundleError(f"sensitive asset type rejected: {relative!r}")
    if parts[0] == "textures" and suffix not in IMAGE_EXTENSIONS:
        raise BundleError(f"texture is not a regular image file: {relative!r}")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_regular_file(source_dir: Path, relative: str) -> bytes:
    """Read one allowlisted regular file without following symlinks."""
    _validate_asset_path(relative)
    path = source_dir.joinpath(*_parts(relative))
    try:
        info = path.lstat()
    except OSError as exc:
        raise BundleError(f"missing source asset {relative!r}: {exc}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise BundleError(f"symlink source asset rejected: {relative!r}")
    if not stat.S_ISREG(info.st_mode):
        raise BundleError(f"source asset is not a regular file: {relative!r}")

    root = source_dir.resolve()
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise BundleError(f"cannot resolve source asset {relative!r}: {exc}") from exc
    if resolved != root and root not in resolved.parents:
        raise BundleError(f"source asset escapes web directory: {relative!r}")

    try:
        return path.read_bytes()
    except OSError as exc:
        raise BundleError(f"cannot read source asset {relative!r}: {exc}") from exc


def _rewrite_local_references(text: str, *, is_js: bool) -> str:
    """Make root-relative local references relative to the export root."""
    if is_js:
        for name in LOCAL_JSON:
            text = text.replace(f'"/{name}"', f'"{name}"')
            text = text.replace(f"'/{name}'", f"'{name}'")
            text = text.replace(f"/{name}", name)
        text = text.replace('"/textures/', '"textures/')
        text = text.replace("'/textures/", "'textures/")
        text = text.replace("/textures/", "textures/")
    return text


def _asset_target(url: str) -> str | None:
    """Map an HTML root-relative asset URL to an exported relative path."""
    clean = url.split("?", 1)[0].split("#", 1)[0]
    if not clean.startswith("/"):
        return None
    source = clean.lstrip("/")
    return EXPORT_ASSETS.get(source)


def _sanitize_html(text: str, exported: Mapping[str, str]) -> str:
    """Keep asset refs local and remove links to absent/remote destinations."""
    exported_targets = set(exported.values())

    def replace_attr(match: re.Match[str]) -> str:
        attr, url = match.group(1), match.group(2)
        low = url.lower()
        if low.startswith(("http://", "https://", "//")):
            return f'data-offline="true" title="{_OFFLINE_TITLE}"'
        if url.startswith("/"):
            target = _asset_target(url)
            if target is not None:
                return f'{attr}="{target}"'
            # A root-relative link to a page that is not part of the export.
            return f'data-offline="true" title="{_OFFLINE_TITLE}"'
        if low.startswith(("mailto:", "javascript:", "data:")):
            return f'data-offline="true" title="{_OFFLINE_TITLE}"'
        clean = url.split("?", 1)[0].split("#", 1)[0]
        if attr.lower() == "src" and clean and clean not in exported_targets:
            raise BundleError(f"HTML references an asset not in the allowlist: {url!r}")
        return match.group(0)

    return _ASSET_ATTR.sub(replace_attr, text)


def _build_payload(source_dir: Path) -> dict[str, bytes]:
    payload: dict[str, bytes] = {}
    for source_rel, output_rel in EXPORT_ASSETS.items():
        _validate_asset_path(source_rel)
        _validate_asset_path(output_rel)
        target = "/".join(_parts(output_rel))
        if target in payload:
            raise BundleError(f"duplicate export path: {target!r}")
        data = _read_regular_file(source_dir, source_rel)
        if source_rel == "solar.html":
            text = data.decode("utf-8")
            data = _sanitize_html(text, EXPORT_ASSETS).encode("utf-8")
        elif source_rel.endswith(".js"):
            text = data.decode("utf-8")
            data = _rewrite_local_references(text, is_js=True).encode("utf-8")
        payload[target] = data
    for name in DOCUMENTS:
        _validate_asset_path(name)
        if name in payload:
            raise BundleError(f"duplicate export path: {name!r}")
        payload[name] = _read_regular_file(REPO_ROOT, name)
    return payload


def _prepare_output(output_dir: Path) -> None:
    if output_dir.is_symlink():
        raise BundleError(f"output path is a symlink: {output_dir}")
    if os.path.lexists(output_dir):
        raise BundleError(f"output path already exists (refusing to overwrite): {output_dir}")
    if _is_hidden(str(output_dir.name)):
        raise BundleError("output directory name must not be hidden")
    try:
        output_dir.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BundleError(f"cannot create output parent directory: {exc}") from exc
    try:
        output_dir.mkdir()
    except FileExistsError as exc:
        raise BundleError(f"output path already exists (refusing to overwrite): {output_dir}") from exc
    except OSError as exc:
        raise BundleError(f"cannot create output directory {output_dir}: {exc}") from exc


def _manifest_bytes(hashes: Mapping[str, str]) -> bytes:
    manifest = {
        "algorithm": "sha256",
        "entrypoint": "index.html",
        "files": dict(hashes),
        "note": (
            "Self-contained ATLAS Solar demo. Serve this directory locally; no remote assets. "
            "Includes LICENSE, ATTRIBUTION.md and MODDING.md."
        ),
    }
    return (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_bundle(output_dir: Path, payload: Mapping[str, bytes]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for relative in sorted(payload):
        path = output_dir.joinpath(*_parts(relative))
        path.parent.mkdir(parents=True, exist_ok=True)
        data = payload[relative]
        try:
            path.write_bytes(data)
        except OSError as exc:
            raise BundleError(f"cannot write {relative!r}: {exc}") from exc
        if path.is_symlink() or not path.is_file():
            raise BundleError(f"exported path is not a regular file: {relative!r}")
        hashes[relative] = _sha256(data)

    manifest_bytes = _manifest_bytes(hashes)
    try:
        (output_dir / _MANIFEST_NAME).write_bytes(manifest_bytes)
    except OSError as exc:
        raise BundleError(f"cannot write manifest: {exc}") from exc
    return hashes


def build_bundle(output_dir: str | os.PathLike[str], *, source_dir: str | os.PathLike[str] | None = None) -> Path:
    """Create a new local static Solar demo bundle and return its path.

    Existing output paths are refused.  The function performs no network or
    browser operations and never publishes anything.
    """
    source = Path(source_dir) if source_dir is not None else SOURCE_DIR
    if not source.is_dir():
        raise BundleError(f"source directory does not exist: {source}")
    output = Path(output_dir).expanduser()
    if not output.is_absolute():
        output = Path.cwd() / output
    output = output.resolve(strict=False)

    source_root = source.resolve()
    if output == source_root or output in source_root.parents:
        raise BundleError("output directory must not contain or replace the source directory")
    if source_root in output.parents:
        raise BundleError("output directory must not be inside the web source directory")

    payload = _build_payload(source_root)
    _prepare_output(output)
    hashes = _write_bundle(output, payload)
    if not hashes:
        raise BundleError("bundle is empty")
    return output


def _zip_bytes(payload: Mapping[str, bytes], manifest_bytes: bytes) -> bytes:
    entries: dict[str, bytes] = {
        f"{ZIP_ENTRY_ROOT}/{_MANIFEST_NAME}": manifest_bytes,
    }
    for relative in sorted(payload):
        _validate_asset_path(relative)
        entries[f"{ZIP_ENTRY_ROOT}/{relative}"] = payload[relative]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (0o644 & 0xFFFF) << 16
            archive.writestr(info, entries[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buffer.getvalue()


def build_zip(
    output_zip: str | os.PathLike[str],
    *,
    source_dir: str | os.PathLike[str] | None = None,
) -> Path:
    """Create a new deterministic local-only Solar demo ZIP and return its path.

    The ZIP contains a top-level ``demo/`` directory with the exported files,
    ``manifest.json``, ``LICENSE``, ``ATTRIBUTION.md`` and ``MODDING.md``.
    Existing outputs and symlinked outputs are refused. No network or browser
    operations are performed and nothing is published.
    """
    source = Path(source_dir) if source_dir is not None else SOURCE_DIR
    if not source.is_dir():
        raise BundleError(f"source directory does not exist: {source}")
    output = Path(output_zip).expanduser()
    if not output.is_absolute():
        output = Path.cwd() / output
    output = output.resolve(strict=False)

    source_root = source.resolve()
    if output == source_root or output in source_root.parents:
        raise BundleError("output archive must not contain or replace the source directory")
    if source_root in output.parents:
        raise BundleError("output archive must not be inside the web source directory")
    if output.is_symlink():
        raise BundleError(f"output path is a symlink: {output}")
    if os.path.lexists(output):
        raise BundleError(f"output path already exists (refusing to overwrite): {output}")
    if _is_hidden(str(output.name)):
        raise BundleError("output archive name must not be hidden")

    payload = _build_payload(source_root)
    if not payload:
        raise BundleError("bundle is empty")
    hashes = {relative: _sha256(payload[relative]) for relative in sorted(payload)}
    manifest_bytes = _manifest_bytes(hashes)
    data = _zip_bytes(payload, manifest_bytes)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BundleError(f"cannot create output parent directory: {exc}") from exc
    try:
        with open(output, "xb") as handle:
            handle.write(data)
    except FileExistsError as exc:
        raise BundleError(f"output path already exists (refusing to overwrite): {output}") from exc
    except OSError as exc:
        raise BundleError(f"cannot write archive {output}: {exc}") from exc
    if output.is_symlink() or not output.is_file():
        raise BundleError(f"output archive is not a regular file: {output}")
    return output


def serve_command(output_dir: str | os.PathLike[str], port: int = 8000) -> str:
    path = Path(output_dir).expanduser().resolve()
    return f'python -m http.server {port} --bind 127.0.0.1 --directory "{path}"'


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a self-contained local Solar demo export (directory or ZIP)."
    )
    parser.add_argument("output_dir", nargs="?", help="new directory to create (must not exist)")
    parser.add_argument(
        "--zip",
        dest="zip_path",
        metavar="PATH",
        help="create a deterministic ZIP archive containing demo/ and notices",
    )
    parser.add_argument("--port", type=int, default=8000, help="port shown in the local serve command")
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        if args.zip_path:
            if args.output_dir:
                parser.error("provide either OUTPUT_DIR or --zip PATH, not both")
            output = build_zip(args.zip_path)
            print(f"Built local Solar demo ZIP: {output}")
            print(f"Contents: {ZIP_ENTRY_ROOT}/ (includes LICENSE, ATTRIBUTION.md, MODDING.md)")
            return 0
        if not args.output_dir:
            parser.error("OUTPUT_DIR or --zip PATH is required")
        output = build_bundle(args.output_dir)
    except BundleError as exc:
        print(f"solar_bundle: {exc}", file=sys.stderr)
        return 1
    print(f"Built local Solar demo: {output}")
    print(f"Manifest: {output / _MANIFEST_NAME}")
    print("Serve locally (never published):")
    print(f"  {serve_command(output, args.port)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
