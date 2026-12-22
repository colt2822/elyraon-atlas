import os, tempfile, subprocess, time, urllib.request
from playwright.sync_api import sync_playwright, expect
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    server = subprocess.Popen(
        ["./start.sh"],
        env=dict(os.environ, ATLAS_DB=tmp + "/test.sqlite", ATLAS_PORT="18137"),
    )
    try:
        url = "http://127.0.0.1:18137/"
        for i in range(50):
            try:
                urllib.request.urlopen(url).close()
                break
            except OSError:
                time.sleep(0.1)
        b = p.chromium.launch(
            executable_path=os.getenv("CHROME"),
            args=["--disable-gpu", "--renderer-process-limit=1"],
        )
        page = b.new_page(viewport=dict(width=1380, height=940))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(4500)
        page.goto(url + "orbit")
        page.wait_for_selector("#fit:not(:empty)")
        page.screenshot(path=".git/snap.png", full_page=True)
        page.click("#play")
        expect(page.locator("#time")).not_to_have_value("180")
        page.click("#play")
        page.click("#plus")
        page.click("#home")
        page.fill("input[name=speed]", "1")
        page.click("#controls button")
        page.get_by_text("Too little radial change").wait_for()
        page.click("#apply")
        expect(page.locator("#historyMenu")).to_have_value("3")
        with page.expect_download() as d:
            page.click("#export")
        import json

        assert (
            abs(
                json.loads(d.value.path().read_text())["orbit"]["samples"][-1][1]
                + 1.524
            )
            < 1e-7
        )
        page.select_option("#historyMenu", "1")
        expect(page.locator("input[name=speed]")).to_have_value("1.1")
        page.set_viewport_size(dict(width=390, height=844))
        page.reload()
        page.wait_for_selector("#fit:not(:empty)")
        page.select_option("#historyMenu", "1")
        expect(page.locator("input[name=speed]")).to_have_value("1.1")
        page.screenshot(path=".git/mobile.png", full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click(".lablink[href=\"/discovery\"]")
        page.click("#suite")
        expect(page.locator(".entry")).to_have_count(6, timeout=15000)
        expect(page.locator("#result")).to_have_text("PASS")
        expect(page.locator("#ranked .score")).to_have_count(91)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=".git/lab-mobile.png", full_page=True)
        page.set_viewport_size(dict(width=1380, height=940))
        page.click("#replay")
        expect(page.locator("#message")).to_contain_text("matched exactly")
        page.screenshot(path=".git/lab.png", full_page=True)
        page.select_option("#kind", "noise")
        page.click("#run")
        expect(page.locator("#result")).to_have_text("REJECTED")
        page.click(".entry:last-child")
        expect(page.locator("#result")).to_have_text("PASS")
        with page.expect_download() as export:
            page.click("#export")
        assert len(json.loads(export.value.path().read_text())["ranked"]) == 91
        page.click(".flightlink")
        expect(page.locator("#verdict")).to_have_text("flyby")
        page.click("#optimize")
        expect(page.locator("#apply")).to_be_visible(timeout=8000)
        page.screenshot(path=".git/flight.png", full_page=True)
        page.click("#apply")
        expect(page.locator("#archive")).to_have_value("3")
        page.click("#switch")
        page.click("#play")
        expect(page.locator("#timeline")).not_to_have_value("150")
        page.click("#play")
        page.select_option("select[name=drive]", "coast")
        expect(page.locator("#optimize")).to_be_disabled()
        page.click(".primary")
        expect(page.locator("#score")).to_have_text("Coast only")
        page.select_option("#archive", "2")
        expect(page.locator("#apply")).to_be_visible()
        with page.expect_download() as export:
            page.click("#download")
        assert json.loads(export.value.path().read_text())["search"]["tested"] == 4096
        page.set_viewport_size(dict(width=390, height=844))
        page.screenshot(path=".git/flight-mobile.png", full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#investigate")
        expect(page.locator("#evidenceTitle")).to_contain_text(
            "Mission 13 re-evaluation", timeout=30000
        )
        expect(page.locator("#verdict")).to_have_text("flyby")
        expect(page.locator("#arrival")).to_contain_text("relativistic-v1")
        expect(page.locator("#arrival")).to_contain_text("1303.607")
        for axis in ("Numerical", "Model validity", "Engineering", "Claim"):
            expect(page.locator("#margin")).to_contain_text(axis + ": UNTESTED")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        current = page.locator("#archive").input_value()
        with page.expect_download() as export:
            page.click("#download")
        flight = json.loads(export.value.path().read_text())
        assert flight["model"] == "relativistic-v1"
        assert flight["encounter"]["status"] == "flyby"
        assert abs(flight["encounter"]["exit"] - 1303.607) < 1e-3
        path = flight["encounter"]["path"]
        assert len(path) > 300
        assert min((x * x + y * y) ** 0.5 for _, x, y, *_ in path) < 5.5
        assert max((x * x + y * y) ** 0.5 for _, x, y, *_ in path) > 50
        assert current == str(flight["id"])
        page.set_viewport_size(dict(width=1380, height=940))
        page.reload()
        expect(page.locator("#verdict")).to_have_text("flyby")
        expect(page.locator("#arrival")).to_contain_text("1303.607")
        expect(page.locator("#archive")).to_have_value(current)
        page.screenshot(path=".git/capture.png", full_page=True)
        page.click(".primary")
        expect(page.locator("#archive")).to_have_value("6")
        expect(page.locator("#verdict")).to_have_text("flyby")
        expect(page.locator("#arrival")).to_contain_text("1303.607")
        expect(page.locator("#evidenceTitle")).to_contain_text("Mission 13 re-evaluation")
        page.click(".researchLink")
        page.click("#run")
        expect(page.locator("#count")).to_have_text("27 / 27", timeout=60000)
        expect(page.locator("#original")).to_have_text("Flyby")
        expect(page.locator("#axes [data-axis]")).to_have_count(4)
        for axis in ("numerical", "model_validity", "engineering", "claim"):
            expect(page.locator('#axes [data-axis="' + axis + '"]')).to_be_visible()
        expect(page.locator("#window")).to_contain_text("Capture window:")
        expect(page.locator("#evidenceState")).to_contain_text("separate axes")
        page.screenshot(path=".git/research.png", full_page=True)
        page.select_option("#metric", "4")
        page.locator("#sweep button").nth(4).click()
        expect(page.locator("#target")).to_have_value("5.2")
        with page.expect_download() as export:
            page.click("#download")
        evidence = json.loads(export.value.path().read_text())
        assert evidence["checks"]["count"] == 405
        assert len(evidence["grid"]) == 27
        page.set_viewport_size(dict(width=390, height=844))
        page.reload()
        expect(page.locator("#count")).to_have_text("27 / 27")
        page.screenshot(path=".git/research-mobile.png", full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click('a[href="/solar"]')
        expect(page.locator("#name")).to_have_text("Saturn")
        assert not errors, errors
        b.close()
        print("Browser checks passed")
    finally:
        server.terminate()
        server.wait()
