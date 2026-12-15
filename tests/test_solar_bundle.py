"""Isolated tests for the local-only Solar demo exporter.

No network, browser, git, or writes outside temporary directories are used.
Run with: .venv/bin/python -m unittest tests.test_solar_bundle -v
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import unittest
import zipfile
from html.parser import HTMLParser
from pathlib import Path

from tools import solar_bundle

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TEXTURES = {
    "earth_clouds.jpg",
    "earth_daymap.jpg",
    "earth_nightmap.jpg",
    "jupiter.jpg",
    "mars.jpg",
    "mercury.jpg",
    "neptune.jpg",
    "pluto.jpg",
    "saturn.jpg",
    "saturn_ring_alpha.png",
    "stars_milky_way.jpg",
    "sun.jpg",
    "uranus.jpg",
    "venus_atmosphere.jpg",
}
EXPECTED_SCRIPTS = {
    "cosmos.js",
    "universe.js",
    "network-model.js",
    "scenarios.js",
    "solar.js",
    "fleet-tools.js",
}


class _Refs(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.assets: list[str] = []
        self.links: list[str] = []
        self.offline: int = 0
        self.remote: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): (value or "") for name, value in attrs}
        for attr in ("src", "href"):
            value = values.get(attr, "")
            if value.lower().startswith(("http://", "https://", "//")):
                self.remote.append(value)
        if tag in ("script", "link"):
            if values.get("src"):
                self.assets.append(values["src"])
            if values.get("href"):
                self.assets.append(values["href"])
        if tag == "a":
            if values.get("href"):
                self.links.append(values["href"])
            if values.get("data-offline") == "true":
                self.offline += 1


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class SolarBundleTests(unittest.TestCase):
    def _build(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        tmp = tempfile.TemporaryDirectory()
        out = Path(tmp.name) / "nested" / "solar-demo"
        built = solar_bundle.build_bundle(out)
        self.assertEqual(built, out.resolve())
        return tmp, built

    def test_build_manifest_and_asset_references(self) -> None:
        tmp, out = self._build()
        self.addCleanup(tmp.cleanup)

        self.assertTrue((out / "index.html").is_file())
        manifest_path = out / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["algorithm"], "sha256")
        self.assertEqual(manifest["entrypoint"], "index.html")
        expected_files = set(solar_bundle.EXPORT_ASSETS.values()) | set(solar_bundle.DOCUMENTS)
        self.assertEqual(set(manifest["files"]), expected_files)
        for notice in solar_bundle.DOCUMENTS:
            self.assertTrue((out / notice).is_file(), notice)
            self.assertGreater((out / notice).stat().st_size, 0, notice)
            self.assertEqual(_sha256(out / notice), _sha256(ROOT / notice), notice)

        # Every file is a regular, non-hidden file; only allowlisted paths exist.
        self.assertEqual(
            {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()},
            set(manifest["files"]) | {"manifest.json"},
        )
        for path in out.rglob("*"):
            self.assertFalse(path.is_symlink(), path)
            self.assertFalse(path.name.startswith("."), path)
            if path.is_file():
                rel = path.relative_to(out).as_posix()
                self.assertNotIn("..", rel.split("/"))
                self.assertNotIn(path.suffix.lower(), {".db", ".sqlite", ".map", ".env"})
        for rel, digest in manifest["files"].items():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
            self.assertEqual(_sha256(out / rel), digest, rel)

        # No parent/secret files and no network calls in copied sources.
        for forbidden in (".env", "runs.sqlite", "capture-preview.png", "PROVIDERS.md"):
            self.assertFalse((out / forbidden).exists(), forbidden)
        for path in out.rglob("*"):
            if path.is_file() and path.suffix in {".js", ".html", ".css"}:
                text = path.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"fetch\(\s*['\"](?:https?:)?//")
                self.assertNotRegex(text, r"\b(?:src|href)=['\"](?:https?:)?//")
                self.assertNotRegex(text, r"url\(\s*['\"]?(?:https?:)?//")

        html = (out / "index.html").read_text(encoding="utf-8")
        refs = _Refs()
        refs.feed(html)
        self.assertEqual(refs.remote, [])
        self.assertGreater(refs.offline, 0)
        self.assertNotRegex(html, r"https?://")
        self.assertIn("textures/", (out / "cosmos.js").read_text(encoding="utf-8"))
        self.assertNotIn('"/textures/', (out / "cosmos.js").read_text(encoding="utf-8"))

        # All script/style refs and all local anchors resolve inside the export.
        for ref in refs.assets:
            clean = ref.split("?", 1)[0].split("#", 1)[0]
            self.assertTrue((out / clean).is_file(), ref)
        for ref in refs.links:
            if ref.startswith("#"):
                continue
            self.assertFalse(ref.startswith("/"), ref)
            clean = ref.split("?", 1)[0].split("#", 1)[0]
            self.assertTrue((out / clean).is_file(), ref)
        self.assertTrue(EXPECTED_SCRIPTS.issubset({Path(a).name for a in refs.assets}))
        self.assertTrue((out / "style.css").is_file())
        self.assertTrue((out / "solar.css").is_file())

        # Expected local data and texture references survive the copy.
        for name in EXPECTED_TEXTURES:
            path = out / "textures" / name
            self.assertTrue(path.is_file(), name)
            self.assertGreater(path.stat().st_size, 0, name)
        for js, expected in (
            ("solar.js", "planets.json"),
            ("universe.js", "tracks.json"),
            ("fleet-tools.js", "crew.json"),
        ):
            text = (out / js).read_text(encoding="utf-8")
            self.assertIn(f'"{expected}"', text)
            self.assertTrue((out / expected).is_file())
            self.assertNotIn(f'"/{expected}"', text)
        self.assertIn("--bind 127.0.0.1", solar_bundle.serve_command(out))
        self.assertIn("python -m http.server", solar_bundle.serve_command(out))

    def test_build_zip_is_deterministic_and_includes_notices(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = solar_bundle.build_zip(Path(tmp) / "one.zip")
            second = solar_bundle.build_zip(Path(tmp) / "two.zip")
            self.assertEqual(first.read_bytes(), second.read_bytes())

            with zipfile.ZipFile(first) as archive:
                self.assertIsNone(archive.testzip())
                names = set(archive.namelist())
                for notice in solar_bundle.DOCUMENTS:
                    self.assertIn(f"demo/{notice}", names)
                self.assertIn("demo/manifest.json", names)
                for name in names:
                    self.assertFalse(Path(name).is_absolute(), name)
                    self.assertNotIn("..", Path(name).parts)
                    for token in ("claude_", "mission003", ".git", "scratch", "preview"):
                        self.assertNotIn(token, name.casefold())
                manifest = json.loads(archive.read("demo/manifest.json"))
                expected = set(solar_bundle.EXPORT_ASSETS.values()) | set(solar_bundle.DOCUMENTS)
                self.assertEqual(set(manifest["files"]), expected)
                for relative, digest in manifest["files"].items():
                    self.assertEqual(_sha256_bytes(archive.read(f"demo/{relative}")), digest)

            with self.assertRaisesRegex(solar_bundle.BundleError, "refusing to overwrite"):
                solar_bundle.build_zip(first)

    def test_refuses_existing_directory_and_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "already-there"
            existing.mkdir()
            with self.assertRaises(solar_bundle.BundleError):
                solar_bundle.build_bundle(existing)
            self.assertEqual(list(existing.iterdir()), [])

            file_path = Path(tmp) / "already-a-file"
            file_path.write_text("keep me", encoding="utf-8")
            with self.assertRaises(solar_bundle.BundleError):
                solar_bundle.build_bundle(file_path)
            self.assertEqual(file_path.read_text(encoding="utf-8"), "keep me")

            self.assertFalse((Path(tmp) / "nested").exists())

    def test_build_is_one_shot(self) -> None:
        tmp, out = self._build()
        self.addCleanup(tmp.cleanup)
        sentinel = out / "keep.txt"
        sentinel.write_text("do not overwrite", encoding="utf-8")
        with self.assertRaises(solar_bundle.BundleError):
            solar_bundle.build_bundle(out)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "do not overwrite")

    def test_secret_parent_is_not_copied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / ".env").write_text("TOKEN=secret", encoding="utf-8")
            (workspace / "runs.sqlite").write_text("db", encoding="utf-8")
            (workspace / "secret.json").write_text("{}", encoding="utf-8")
            out = solar_bundle.build_bundle(workspace / "demo")
            names = {p.name for p in out.rglob("*")}
            self.assertNotIn(".env", names)
            self.assertNotIn("runs.sqlite", names)
            self.assertNotIn("secret.json", names)
            self.assertNotIn("TOKEN=secret", "".join(p.read_text(errors="ignore") for p in out.iterdir() if p.is_file()))

    def test_symlink_source_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            source.mkdir()
            os.symlink(ROOT / "web" / "solar.html", source / "solar.html")
            with self.assertRaisesRegex(solar_bundle.BundleError, "symlink"):
                solar_bundle.build_bundle(Path(tmp) / "out", source_dir=source)
            self.assertFalse((Path(tmp) / "out").exists())

    def test_output_inside_web_source_is_rejected(self) -> None:
        target = ROOT / "web" / "would-be-export"
        self.assertFalse(target.exists())
        with self.assertRaises(solar_bundle.BundleError):
            solar_bundle.build_bundle(target)

    def test_internal_scratch_paths_are_rejected(self) -> None:
        for relative in (
            "CLAUDE_HANDOFF.md",
            "atlas/evidence/mission003/__init__.py",
            "atlas/evidence/astra003/checkpoint_deadbeef.jsonl",
            "OPUS_REVIEW.md",
            "ATLAS_BACKLOG.csv",
            "ATLAS_ROADMAP.md",
            "capture-preview.png",
            "preview.png",
            "__pycache__/leak.pyc",
            ".pytest_cache/v/cache/nodeids",
            "node_modules/pkg/index.js",
        ):
            with self.subTest(relative=relative):
                with self.assertRaises(solar_bundle.BundleError):
                    solar_bundle._validate_asset_path(relative)


if __name__ == "__main__":
    unittest.main(verbosity=2)
