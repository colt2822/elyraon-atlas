import hashlib
import json
import os
import sys
import tempfile
import threading
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools.solar_bundle import build_bundle
from playwright.sync_api import expect, sync_playwright


SCRATCH_TOKENS = (
    "claude_",
    "mission003",
    "checkpoint",
    "preview",
    "opus_review",
    "atlas_backlog",
    "atlas_roadmap",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    ".git",
    ".venv",
)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def _assert_safe_zip(names):
    for name in names:
        pure = Path(name)
        if pure.is_absolute() or ".." in pure.parts:
            raise AssertionError(f"unsafe ZIP path: {name!r}")
        if any(part.startswith(".") for part in pure.parts if part not in ("", ".")):
            raise AssertionError(f"hidden ZIP path: {name!r}")
        lowered = name.casefold()
        for token in SCRATCH_TOKENS:
            if token in lowered:
                raise AssertionError(f"internal scratch entry in ZIP: {name!r}")


def _prepare_demo(tmp):
    demo = Path(tmp) / "demo"
    args = sys.argv[1:]
    if args:
        if len(args) != 2 or args[0] != "--zip":
            raise SystemExit("usage: solar_bundle_browser.py [--zip PATH]")
        zip_path = Path(args[1])
        with zipfile.ZipFile(zip_path) as archive:
            if archive.testzip() is not None:
                raise AssertionError("ZIP failed its CRC check")
            names = archive.namelist()
            _assert_safe_zip(names)
            try:
                archive.extractall(tmp, filter="data")
            except TypeError:
                # Python builds before the zipfile filter argument; paths were
                # already validated above.
                archive.extractall(tmp)
        manifest = json.loads((demo / "manifest.json").read_text(encoding="utf-8"))
        files = manifest["files"]
        on_disk = {
            path.relative_to(demo).as_posix()
            for path in demo.rglob("*")
            if path.is_file()
        }
        if on_disk != set(files) | {"manifest.json"}:
            raise AssertionError(f"unexpected demo files: {sorted(on_disk ^ (set(files) | {'manifest.json'}))}")
        for relative, digest in files.items():
            actual = hashlib.sha256((demo / relative).read_bytes()).hexdigest()
            if actual != digest:
                raise AssertionError(f"ZIP digest mismatch: {relative}")
    else:
        build_bundle(demo)
    return demo


def main():
    errors = []
    bad_http = []
    remote = []

    with tempfile.TemporaryDirectory() as tmp:
        demo = _prepare_demo(tmp)

        handler = partial(QuietHandler, directory=str(demo))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = server.server_address[1]
        base_url = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        allowed = urlparse(base_url)

        def route_handler(route):
            parsed = urlparse(route.request.url)
            if parsed.scheme in ("data", "blob", "about"):
                route.continue_()
                return
            if (
                parsed.scheme in ("http", "https")
                and parsed.hostname == allowed.hostname
                and parsed.port == allowed.port
            ):
                route.continue_()
                return
            remote.append(route.request.url)
            route.abort()

        try:
            with sync_playwright() as p:
                chrome = os.environ.get("CHROME")

                browser = p.chromium.launch(
                    executable_path=chrome,
                    headless=True,
                    args=["--disable-gpu", "--renderer-process-limit=1"],
                )
                context = browser.new_context()
                context.route("**/*", route_handler)
                try:
                    page = context.new_page()
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    page.on(
                        "response",
                        lambda res: bad_http.append(f"{res.status} {res.url}")
                        if res.status >= 400
                        else None,
                    )
                    page.on("dialog", lambda dialog: dialog.accept())

                    page.goto(base_url + "/", wait_until="load")
                    page.wait_for_selector("#loadExample", state="visible")
                    page.click("#loadExample")

                    page.wait_for_selector("#compareTable", state="visible")
                    compare_text = page.text_content("#compareTable") or ""
                    for word in ("Human", "Robot", "Probe"):
                        assert word in compare_text, (
                            f"{word!r} missing from comparison text: {compare_text!r}"
                        )

                    page.wait_for_selector("#exportBundle", state="visible")
                    with page.expect_download() as download_info:
                        page.click("#exportBundle")

                    export_path = Path(tmp) / "bundle-export.json"
                    download_info.value.save_as(str(export_path))
                    bundle = json.loads(export_path.read_text(encoding="utf-8"))

                    bundle_hash = bundle.get("hash")
                    assert isinstance(bundle_hash, str)
                    assert len(bundle_hash) == 64
                    assert all(ch in "0123456789abcdef" for ch in bundle_hash.lower())

                    page.set_input_files("#bundleFile", str(export_path))
                    expect(page.locator("#bundleStatus")).to_contain_text("Imported and verified")
                    imported_hash = page.evaluate(
                        "() => window.AtlasFleetTools.getState().bundle?.hash"
                    )
                    assert imported_hash == bundle_hash
                    saved = page.evaluate("atlasFleet.getPlan()")
                    page.locator("#transitScrub").press("End")
                    expect(page.locator("#transitState")).to_contain_text("Arrived")
                    # Only the local static server is available. Remote requests fail.
                    page.reload()
                    expect(page.locator("#transitState")).to_contain_text("At departure")
                    expect(page.locator("#bundleHash")).to_contain_text(bundle_hash)
                    assert page.evaluate("AtlasFleetTools.getState().bundle.hash") == bundle_hash
                    assert page.evaluate("atlasFleet.getPlan()") == saved
                    assert page.evaluate("AtlasFleetTools.getState().time.delivered") == 0

                    # Pointer drag on the canvas rotates without opening a site panel.
                    canvas = page.locator("#map")
                    canvas.scroll_into_view_if_needed()
                    box = canvas.bounding_box()
                    assert box, "map has no layout box"
                    cx, cy = box["x"] + box["width"] * 0.45, box["y"] + box["height"] * 0.5
                    page.mouse.move(cx, cy)
                    page.mouse.down()
                    page.mouse.move(cx + 50, cy + 10, steps=4)
                    page.mouse.move(cx, cy, steps=4)
                    page.mouse.up()
                    expect(page.locator("#fleetPanel")).to_be_hidden()

                    # Two tabs share localStorage; wait for the storage event then
                    # confirm a stale editor cannot overwrite the newer station.
                    peer = context.new_page()
                    peer.on("pageerror", lambda exc: errors.append(str(exc)))
                    peer.goto(base_url + "/", wait_until="load")
                    expect(peer.locator("#transitScrub")).to_be_enabled()
                    assert peer.evaluate("atlasFleet.getPlan().sites.length") >= 1
                    for editor, name in ((page, "Old draft"), (peer, "Newer station")):
                        editor.evaluate("atlasFleet.show(atlasFleet.getPlan().sites[0].id)")
                        editor.fill('#fleetForm [data-name="name"]', name)
                    peer.click("#fleetForm button")
                    expect(peer.locator("#fleetTitle")).to_contain_text("Newer station")
                    expect(page.locator("#workbenchRouteDetail")).to_contain_text("Newer station")
                    snapshot = """() => [localStorage.getItem('atlas.network.v1'),
                                         localStorage.getItem('atlas.network.v1.rev'),
                                         atlasFleet.getPlan()]"""
                    saved = peer.evaluate(snapshot)
                    with page.expect_event("dialog") as event:
                        page.click("#fleetForm button")
                    assert "changed" in event.value.message
                    assert page.evaluate(snapshot) == saved
                    page.reload()
                    expect(page.locator("#transitScrub")).to_be_enabled()
                    assert page.evaluate(snapshot) == saved
                    peer.close()
                finally:
                    context.close()

                # Touch-enabled mobile viewport: tap the example and canvas.
                touch_context = browser.new_context(
                    viewport={"width": 375, "height": 667},
                    has_touch=True,
                    reduced_motion="reduce",
                )
                touch_context.route("**/*", route_handler)
                try:
                    touch = touch_context.new_page()
                    touch.on("pageerror", lambda exc: errors.append(str(exc)))
                    touch.on(
                        "response",
                        lambda res: bad_http.append(f"{res.status} {res.url}")
                        if res.status >= 400
                        else None,
                    )
                    touch.on("dialog", lambda dialog: dialog.accept())
                    touch.goto(base_url + "/", wait_until="load")
                    touch.tap("#loadExample")
                    touch.wait_for_selector("#compareTable", state="visible")
                    touch_canvas = touch.locator("#map")
                    touch_canvas.scroll_into_view_if_needed()
                    touch_box = touch_canvas.bounding_box()
                    assert touch_box, "map has no layout box on touch viewport"
                    touch_canvas.tap(
                        position={
                            "x": touch_box["width"] * 0.23,
                            "y": touch_box["height"] * 0.33,
                        }
                    )
                    expect(touch.locator("#fleetPanel")).to_be_visible()
                    expect(touch.locator("#fleetTitle")).not_to_be_empty()
                    expect(touch.locator("#fleetForm")).to_be_visible()
                    touch.tap("#fleetClose")
                    expect(touch.locator("#fleetPanel")).to_be_hidden()
                    overflow = touch.evaluate(
                        "() => document.documentElement.scrollWidth > window.innerWidth + 1 || "
                        "document.body.scrollWidth > window.innerWidth + 1"
                    )
                    assert not overflow
                finally:
                    touch_context.close()
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    assert not bad_http, "HTTP >=400:\n" + "\n".join(bad_http)
    assert not remote, "Remote requests:\n" + "\n".join(remote)
    assert not errors, "Page errors:\n" + "\n".join(errors)


if __name__ == "__main__":
    main()
