"""Tests for the deterministic, allowlisted offline release builder."""

from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from tools import release

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_EXTRAS = {
    ".env",
    ".gitignore",
    "runs.sqlite",
    "atlas/evidence/astra003/checkpoint_deadbeef.jsonl",
    "atlas/evidence/mission003/__init__.py",
    "tests/evidence/mission003/test_mission003.py",
    "CLAUDE_HANDOFF.md",
    "preview.png",
    "atlas/__pycache__/leak.pyc",
    "node_modules/pkg/index.js",
    "web/.hidden",
}


class ReleaseTests(unittest.TestCase):
    def test_extracted_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = release.build_release(Path(tmp) / "out")
            with tarfile.open(out / release.ARCHIVE_NAME) as tar:
                tar.extractall(tmp, filter="data")
            subprocess.run([sys.executable, "-I", "-c",
                            "import sys; sys.path.insert(0, '.'); from atlas import server, labs; "
                            "assert set(labs.kinds(server.Handler.lab_loader)) == set(labs.KINDS)"],
                           cwd=Path(tmp) / release.ARCHIVE_ROOT, check=True)

    def _source(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "source"
        source.mkdir()
        for relative in release.ALLOWLIST:
            path = source.joinpath(*relative.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture:" + relative.encode("ascii"))
        for relative in FORBIDDEN_EXTRAS:
            path = source.joinpath(*relative.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"do not ship")
        return tmp, source

    def test_build_is_deterministic_and_allowlisted(self) -> None:
        tmp, source = self._source()
        first = release.build_release(Path(tmp.name) / "one", source_root=source)
        # Different source mtimes must not change the release bytes.
        os.utime(source / "README.md", (123456789, 123456789))
        second = release.build_release(Path(tmp.name) / "two", source_root=source)

        self.assertEqual(
            (first / release.ARCHIVE_NAME).read_bytes(),
            (second / release.ARCHIVE_NAME).read_bytes(),
        )
        self.assertEqual(
            (first / release.SUMS_NAME).read_bytes(),
            (second / release.SUMS_NAME).read_bytes(),
        )
        self.assertEqual(
            (first / release.MANIFEST_NAME).read_bytes(),
            (second / release.MANIFEST_NAME).read_bytes(),
        )
        manifest = release.verify_release(first)
        self.assertEqual(set(manifest["files"]), set(release.ALLOWLIST))

        with tarfile.open(first / release.ARCHIVE_NAME, mode="r:gz") as tar:
            members = tar.getmembers()
        names = {member.name for member in members}
        self.assertEqual(
            names, {f"{release.ARCHIVE_ROOT}/{relative}" for relative in release.ALLOWLIST}
        )
        for member in members:
            self.assertTrue(member.isfile())
            self.assertFalse(member.issym() or member.islnk())
            self.assertEqual(member.mtime, 0)
            self.assertEqual((member.uid, member.gid), (0, 0))
            self.assertNotIn("..", member.name.split("/"))
            lowered = member.name.casefold()
            for token in (
                "mission003",
                "checkpoint",
                "claude_",
                "__pycache__",
                "node_modules",
                ".env",
                ".sqlite",
                "preview.png",
            ):
                self.assertNotIn(token, lowered)
        self.assertTrue((first / release.SUMS_NAME).read_text().strip().endswith(release.ARCHIVE_NAME))

    def test_refuses_symlink_source(self) -> None:
        tmp, source = self._source()
        target = Path(tmp.name) / "outside.txt"
        target.write_bytes(b"outside")
        linked = source / "atlas" / "__init__.py"
        linked.unlink()
        os.symlink(target, linked)
        output = Path(tmp.name) / "out"
        with self.assertRaisesRegex(release.ReleaseError, "symlink"):
            release.build_release(output, source_root=source)
        self.assertFalse(output.exists())

    def test_refuses_existing_output(self) -> None:
        tmp, source = self._source()
        output = Path(tmp.name) / "already-there"
        output.mkdir()
        sentinel = output / "keep.txt"
        sentinel.write_text("keep", encoding="utf-8")
        with self.assertRaisesRegex(release.ReleaseError, "refusing to overwrite"):
            release.build_release(output, source_root=source)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
        self.assertEqual({path.name for path in output.iterdir()}, {"keep.txt"})

    def test_verification_rejects_tampering(self) -> None:
        tmp, source = self._source()
        output = release.build_release(Path(tmp.name) / "out", source_root=source)
        archive = output / release.ARCHIVE_NAME
        original = archive.read_bytes()
        archive.write_bytes(original + b"tamper")
        with self.assertRaisesRegex(release.ReleaseError, "SHA-256|size"):
            release.verify_release(output)

        archive.write_bytes(original)
        sums = output / release.SUMS_NAME
        sums.write_text("0" * 64 + f"  {release.ARCHIVE_NAME}\n", encoding="ascii")
        with self.assertRaisesRegex(release.ReleaseError, "SHA256SUMS"):
            release.verify_release(output)

    def test_repository_allowlist_is_complete_and_safe(self) -> None:
        for relative in release.ALLOWLIST:
            release._validate_path(relative)
            info = (ROOT / relative).lstat()
            self.assertTrue((info.st_mode & 0o170000) == 0o100000, relative)
        self.assertFalse(any("mission003" in path for path in release.ALLOWLIST))
        self.assertFalse(any(Path(path).name.startswith("CLAUDE_") for path in release.ALLOWLIST))
        for notice in ("LICENSE", "ATTRIBUTION.md", "MODDING.md"):
            self.assertIn(notice, release.ALLOWLIST)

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
                with self.assertRaises(release.ReleaseError):
                    release._validate_path(relative)


if __name__ == "__main__":
    unittest.main(verbosity=2)
