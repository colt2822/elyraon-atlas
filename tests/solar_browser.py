"""Solar explorer regression. CHROME can point at a local headless shell."""

import os, math, threading
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


class Static(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header(
            "Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'"
        )
        super().end_headers()

    def do_GET(self):
        if self.path == "/solar":
            self.path = "/solar.html"
        return super().do_GET()

    def __init__(self, *args, **kwargs):
        super().__init__(
            *args, directory=str(Path(__file__).resolve().parents[1] / "web"), **kwargs
        )

    def log_message(self, *args):
        pass


with HTTPServer(("127.0.0.1", 0), Static) as server, sync_playwright() as p:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME"),
        args=["--disable-gpu", "--renderer-process-limit=1"],
    )
    page = browser.new_page(viewport={"width": 1380, "height": 960})
    errors = []
    page.on("pageerror", lambda e: errors.append(e))
    page.set_default_timeout(4500)
    page.goto(
        os.getenv("ATLAS_SOLAR_URL", f"http://127.0.0.1:{server.server_port}/solar")
    )
    expect(page.locator("#name")).to_have_text("Saturn")
    expect(page.locator("#portrait")).to_have_attribute(
        "data-loaded", "9", timeout=15000
    )
    page.screenshot(path=".git/solar.png", full_page=True)
    page.get_by_role("button", name="Earth", exact=True).click()
    page.click("#portrait")
    expect(page.locator("#detail")).to_be_visible()
    page.screenshot(path=".git/earth.png")
    page.keyboard.press("ArrowRight")
    assert page.evaluate("longitudes[2]") != 0
    page.locator("#lightAngle").press("End")
    expect(page.locator("#angleValue")).to_have_text("155°")
    page.keyboard.press("Escape")
    expect(page.locator("#detail")).to_be_hidden()
    page.get_by_role("button", name="Saturn", exact=True).click()
    page.fill("#date", "2000-01-01")
    # Regress the J2000 snapshot against Horizons vectors. Target IDs 1 through
    # 9, center 500@10, TLIST 2451545.0, ecliptic J2000, AU-D. These tolerances
    # are for this epoch only and do not bound errors over the entire interval.
    reference = [
        [-0.1300936053754522, -0.4472876181353563, -0.02459830695805179],
        [-0.718302296345389, -0.03265430819980606, 0.04101418202684621],
        [-0.1771587841839055, 0.9672193524609504, -1.139275508446145e-06],
        [1.390715921746287, -0.01341631815233992, -0.03446766277585426],
        [4.001177161126058, 2.938576106966103, -0.101785276633744],
        [6.406408859532809, 6.569989616912557, -0.3690764262448534],
        [14.43185661438178, -13.73432146877096, -0.2381416877992503],
        [16.81204696805288, -24.99176288928469, 0.1272228799202476],
        [-9.87535222992358, -27.95879662619036, 5.850445916486538],
    ]
    for i, (expected, tolerance) in enumerate(
        zip(reference, [0.0001] * 4 + [0.02, 0.04, 0.02, 0.02, 1e-7])
    ):
        xyz = page.evaluate("(i)=>pos(i,2451545)", i)
        assert math.dist(xyz, expected) < tolerance, (i, xyz)
    with page.expect_download() as event:
        page.click("#download")
    vector_rows = event.value.path().read_text().strip().splitlines()
    assert len(vector_rows) == 10 and vector_rows[6].startswith("Saturn,2451545,")
    page.click("#play")
    expect(page.locator("#date")).not_to_have_value("2000-01-01")
    page.click("#play")
    page.click("#jump")
    page.select_option("#scale", "inner")
    expect(page.locator("#name")).to_have_text("Mars")
    page.get_by_role("button", name="Pluto").click()
    page.fill("#date", "2050-12-31")
    expect(page.locator("#windowTitle")).to_have_text("Next 0 days")
    assert "NaN" not in page.inner_text("main")
    page.fill("#date", "1800-01-01")
    assert "NaN" not in page.inner_text("main")
    page.click("#today")
    page.click("#plus")
    page.click("#reset")
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("button", name="Earth").click()
    expect(page.locator("#name")).to_have_text("Earth")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.screenshot(path=".git/solar-mobile.png", full_page=True)
    page.click("#portrait")
    assert page.evaluate("detail.scrollWidth<=detail.clientWidth")
    page.click("#exitDetail")
    assert not errors, errors
    browser.close()
    server.shutdown()
    print("Solar checks passed")
