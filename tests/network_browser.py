"""Mission Network browser acceptance checks. Set CHROME for a local headless shell."""

import json
import math
import os
import socket
import sys
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def exercise(page, url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.set_default_timeout(5000)
    page.emulate_media(reduced_motion="reduce")

    def field(name):
        return page.locator(f"#draft [name={name}]")

    def fill(**values):
        for name, value in values.items():
            field(name).fill(str(value))

    def export():
        with page.expect_download() as event:
            page.click("#exportPlan")
        return json.loads(event.value.path().read_text())

    def upload(plan):
        page.set_input_files(
            "#file",
            dict(
                name="plan.json",
                mimeType="application/json",
                buffer=json.dumps(plan).encode(),
            ),
        )

    def mass(label, expected):
        metric = page.locator("#preview div").filter(has_text=label).locator("b")
        text = metric.inner_text()
        assert text.endswith(" kg")
        value = float(text.removesuffix(" kg").replace(",", ""))
        assert math.isclose(value, expected, abs_tol=0.00051), (label, value, expected)

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    page.goto(url + "/network")
    expect(page.locator("#routes .row").first).to_be_visible()
    page.screenshot(path=ROOT / ".git/network.png", full_page=True)
    page.click("#newSite")
    field("kind").select_option("Station")
    field("body").select_option("Mars")
    fill(name="Ares relay", alt=280)
    page.click("#save")
    relay = page.locator("#sites .row").filter(has_text="Ares relay")
    expect(relay).to_have_count(1)
    relay.locator("button").first.click()
    expect(field("alt")).to_have_value("280")
    page.click("#delete")
    expect(relay).to_have_count(0)

    # Integrated /solar coverage: map picks and the fleet panel share saved sites.
    page.goto(url + "/solar")
    expect(page.locator("#map")).to_be_visible()
    expect(page.locator("#networkLink")).to_have_count(0)

    def click_map(x_frac, y_frac):
        map_view = page.locator("#map")
        map_view.scroll_into_view_if_needed()
        box = map_view.bounding_box()
        assert box, "map has no layout box"
        page.mouse.click(
            box["x"] + box["width"] * x_frac,
            box["y"] + box["height"] * y_frac,
        )

    click_map(0.15, 0.20)
    panel = page.locator("#fleetPanel")
    expect(panel).to_be_visible()
    expect(page.locator('#fleetForm [data-name="custom"]')).to_have_value("Waypoint")
    page.fill('#fleetForm [data-name="name"]', "L1 depot")
    page.click("#fleetForm button")

    ships = page.locator("#fleetShips")
    ships.locator('input[placeholder="Ship group name"]').fill("Nyx")
    ships.locator('input[type="number"]').nth(0).fill("2")
    ships.locator('input[type="number"]').nth(1).fill("500")
    ships.locator("select").select_option("Human")
    ships.get_by_role("button", name="Add ship").click()
    expect(ships).to_contain_text("Nyx")

    page.reload()
    page.wait_for_function(
        "window.atlasFleet && window.atlasFleet.getPlan().ships.length > 0"
    )
    saved_plan = page.evaluate("window.atlasFleet.getPlan()")
    point_site = next(s for s in saved_plan["sites"] if s["name"] == "L1 depot")
    assert point_site["body"] == "Custom"
    assert len(point_site["point"]) == 3
    assert all(
        isinstance(value, (int, float)) and math.isfinite(value)
        for value in point_site["point"]
    )
    saved_ship = next(s for s in saved_plan["ships"] if s["name"] == "Nyx")
    assert saved_ship["siteId"] == point_site["id"]
    assert saved_ship["count"] == 2
    assert math.isclose(saved_ship["dry"], 500)
    page.evaluate("(id) => window.atlasFleet.show(id)", point_site["id"])
    expect(panel).to_be_visible()
    expect(page.locator('#fleetForm [data-name="name"]')).to_have_value("L1 depot")
    for axis, value in zip("xyz", point_site["point"]):
        shown = float(
            page.locator(f'#fleetForm [data-name="point.{axis}"]').input_value()
        )
        assert math.isclose(shown, value, abs_tol=1e-9), (axis, shown, value)
    expect(page.locator("#fleetShips")).to_contain_text("Nyx")

    page.click("#fleetClose")
    expect(panel).to_be_hidden()
    page.select_option("#target", "Earth")
    click_map(0.5, 0.5)
    expect(panel).to_be_visible()
    expect(page.locator("#fleetForm input[readonly]")).to_have_value("Earth")
    page.fill('#fleetForm [data-name="name"]', "Earth port")
    page.click("#fleetForm button")
    expect(panel).to_be_visible()
    assert page.url.rstrip("/").endswith("/solar")
    assert page.evaluate(
        "(() => { const r = document.getElementById('fleetPanel').getBoundingClientRect();"
        " return r.left >= -1 && r.right <= innerWidth + 1; })()"
    ), "fleet panel left the viewport"

    page.set_viewport_size(dict(width=390, height=844))
    fits()
    assert page.evaluate(
        "(() => { const p = document.getElementById('fleetPanel');"
        " if (!p || p.hidden) return false;"
        " const r = p.getBoundingClientRect();"
        " return r.left >= -1 && r.right <= innerWidth + 1; })()"
    ), "fleet panel overflows the mobile viewport"
    page.set_viewport_size(dict(width=1380, height=940))

    saved_plan = page.evaluate("window.atlasFleet.getPlan()")
    assert any(
        site["name"] == "Earth port" and site["body"] == "Earth"
        for site in saved_plan["sites"]
    )
    page.evaluate("localStorage.clear()")

    # Legacy deep links still open the matching network draft directly.
    page.goto(url + "/network#Moon")
    expect(field("body")).to_have_value("Moon")
    sites = page.locator("#sites .row")
    routes = page.locator("#routes .row")
    expect(page.locator("#diagram svg")).to_be_visible()
    fits()

    field("kind").select_option("Base")
    field("profile").select_option("Human")
    fill(name="Crater lab", dry=1000, count=2, days=30)
    expect(field("daily")).to_have_value("4")
    mass("Site mass", 2320)
    field("profile").select_option("Robot")
    expect(field("unit")).to_have_value("180")
    mass("Site mass", 1436)
    field("profile").select_option("Probe")
    expect(field("daily")).to_have_value("0")
    mass("Site mass", 1060)
    expect(field("alt")).to_be_hidden()
    field("body").select_option("Jupiter")
    expect(page.locator("#save")).to_be_disabled()
    field("body").select_option("Moon")
    page.click("#save")
    lab = sites.filter(has_text="Crater lab")
    expect(lab).to_have_count(1)
    lab.locator("button").first.click()
    fill(name="Tycho lab")
    page.click("#save")
    expect(lab).to_have_count(0)
    lab = sites.filter(has_text="Tycho lab")
    expect(lab).to_have_count(1)
    lab_id = next(
        site["id"] for site in export()["sites"] if site["name"] == "Tycho lab"
    )

    page.click("#newRoute")
    field("from").select_option("earth")
    field("to").select_option(lab_id)
    field("mode").select_option("Manual")
    field("profile").select_option("Human")
    fill(
        name="Lab cargo", dry=1000, count=2, dv=3, days=10, cargo=100, share=50, isp=450
    )
    mass("Mass before fuel", 2790)
    field("profile").select_option("Robot")
    mass("Mass before fuel", 2062)
    field("profile").select_option("Probe")
    expect(field("unit")).to_have_value("25")
    mass("Delivered payload", 630)
    mass("Mass before fuel", 1690)
    mass("Departure mass", 1690 * math.exp(3000 / (9.80665 * 450)))
    fill(share=101)
    expect(page.locator("#save")).to_be_disabled()
    fill(share=50)
    page.click("#save")
    cargo = routes.filter(has_text="Lab cargo")
    expect(cargo).to_have_count(1)
    cargo.locator("button").first.click()
    fill(name="Tycho delivery", cargo=250)
    page.click("#save")
    expect(cargo).to_have_count(0)
    cargo = routes.filter(has_text="Tycho delivery")
    expect(cargo).to_have_count(1)
    page.reload()
    expect(cargo).to_have_count(1)
    cargo.locator("button").first.click()
    expect(field("cargo")).to_have_value("250")
    expect(field("profile")).to_have_value("Probe")
    mass("Delivered payload", 780)

    # Half of a 400 kg increase in saved site mass must reach the flight.
    lab.locator("button").first.click()
    fill(dry=1400)
    page.click("#save")
    cargo.locator("button").first.click()
    mass("Delivered payload", 980)
    mass("Departure mass", 2040 * math.exp(3000 / (9.80665 * 450)))

    page.set_viewport_size(dict(width=390, height=844))
    fits()
    if page.is_enabled("#clear"):
        page.click("#clear")
    outbound, inbound = [routes.nth(i).locator("button").last for i in (0, 1)]
    outbound.click()
    first = page.inner_text("#sums")
    assert first.strip()
    inbound.click()
    assert page.inner_text("#sums") != first
    page.click("#back")
    expect(page.locator("#sums")).to_have_text(first)
    inbound.click()
    saved = export()
    assert saved["chain"] == [route["id"] for route in saved["routes"][:2]]
    fits()
    page.screenshot(path=ROOT / ".git/network-mobile.png", full_page=True)
    page.click("#clear")

    # A referenced destination cannot be silently deleted.
    lab.locator("button").first.click()
    page.click("#delete")
    expect(lab).to_have_count(1)
    expect(cargo).to_have_count(1)
    cargo.locator("button").first.click()
    page.click("#delete")
    expect(cargo).to_have_count(0)
    lab.locator("button").first.click()
    page.click("#delete")
    expect(lab).to_have_count(0)

    upload(saved)
    expect(lab).to_have_count(1)
    expect(cargo).to_have_count(1)
    page.reload()
    assert export() == saved
    broken = dict(saved, chain=[saved["chain"][0]] * 2)
    upload(broken)
    expect(page.locator("#status")).to_contain_text("Import failed")
    assert export() == saved
    fits()
    page.goto(url + "/network#Proxima%20Centauri")
    expect(field("body")).to_have_value("Custom")
    expect(field("custom")).to_have_value("Proxima Centauri")

    with page.expect_event("dialog") as confirmation:
        page.click("#blankPlan")
    assert confirmation.value.type == "confirm"
    expect(sites).to_have_count(0)
    expect(routes).to_have_count(0)
    expect(page.locator("#newRoute")).to_be_disabled()
    expect(field("name")).to_have_value("")
    expect(field("body")).to_have_value("Earth")
    fill(name="First station", alt=400)
    page.click("#save")
    expect(sites).to_have_count(1)
    page.reload()
    expect(sites).to_have_count(1)
    expect(sites.first).to_contain_text("First station")
    assert export()["chain"] == []
    assert not errors, errors


@contextmanager
def network_server():
    preview = os.getenv("ATLAS_NETWORK_URL")
    if preview:
        yield preview.rstrip("/").removesuffix("/network")
        return
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        server = subprocess.Popen(
            [sys.executable, "-m", "atlas.server"],
            cwd=ROOT,
            env=dict(os.environ, ATLAS_DB=tmp + "/test.sqlite", ATLAS_PORT=str(port)),
        )
        try:
            for _ in range(100):
                try:
                    urlopen(url + "/network", timeout=1).close()
                    break
                except OSError:
                    if server.poll() is not None:
                        raise
                    time.sleep(0.1)
            else:
                raise RuntimeError("Network server startup timed out")
            yield url
        finally:
            server.terminate()
            server.wait()


if __name__ == "__main__":
    with network_server() as url, sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.getenv("CHROME"),
            args=["--disable-gpu", "--renderer-process-limit=1"],
        )
        page = browser.new_page(viewport=dict(width=1380, height=940))
        exercise(page, url)
        page.evaluate("localStorage.clear()")
        browser.close()
        print("Network browser checks passed")
