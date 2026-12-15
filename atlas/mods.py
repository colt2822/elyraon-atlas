"""Thin Python client for tools/atlas-mod.cjs.

Delegates to Node with an argv list (never a shell), a fixed working
directory, and a minimal environment. No network access and no eval.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "atlas-mod.cjs"
MAX_ARGS = 3
TIMEOUT = 120
BASE_ENV = {
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
    "NO_COLOR": "1",
    "PATH": "/usr/local/bin:/usr/bin:/bin",
}
COMMANDS = ("init", "validate", "test", "build")


class ModError(RuntimeError):
    """Raised when the Node mod tool is unavailable or rejects a mod."""


def node_binary() -> str:
    found = shutil.which("node", path=BASE_ENV["PATH"]) or shutil.which("node")
    if not found:
        raise ModError("node executable not found on PATH")
    return found


def run_mod(command: str, *args: object, timeout: int = TIMEOUT) -> subprocess.CompletedProcess:
    if command not in COMMANDS:
        raise ModError(f"unknown command: {command}")
    argv = [node_binary(), str(SCRIPT), command]
    for value in args:
        text = str(value)
        if "\x00" in text:
            raise ModError("arguments must not contain NUL bytes")
        argv.append(text)
    if len(argv) > 3 + MAX_ARGS:
        raise ModError("too many arguments")
    try:
        return subprocess.run(
            argv,
            cwd=str(ROOT),
            env=dict(BASE_ENV),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ModError(f"node delegation failed: {error}") from error


def _delegate(command: str, *args: object) -> str:
    result = run_mod(command, *args)
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "").strip()
        raise ModError(message or f"node exited with status {result.returncode}")
    return result.stdout


def init(path: object) -> str:
    return _delegate("init", path)


def validate(path: object) -> str:
    return _delegate("validate", path)


def test(path: object) -> str:
    return _delegate("test", path)


def build(path: object, output: object | None = None) -> str:
    if output is None:
        return _delegate("build", path)
    return _delegate("build", path, output)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m atlas.mods",
        description="Validate, test, and build local ATLAS crew mods via Node.",
    )
    parser.add_argument("command", choices=list(COMMANDS))
    parser.add_argument("path")
    parser.add_argument("output", nargs="?")
    args = parser.parse_args(argv)
    if args.command != "build" and args.output is not None:
        parser.error(f"{args.command} does not take OUTPUT")
    try:
        if args.command == "build":
            text = build(args.path, args.output)
        else:
            text = {"init": init, "validate": validate, "test": test}[args.command](args.path)
    except ModError as error:
        print(f"atlas.mods: {error}", file=sys.stderr)
        return 1
    print(text, end="" if text.endswith("\n") else "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
