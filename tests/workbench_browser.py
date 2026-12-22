import os
import sys
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from network_browser import network_server
from playwright.sync_api import expect, sync_playwright


def main():
    errors = []
    with network_server() as base_url, tempfile.TemporaryDirectory() as tmp:
        with sync_playwright() as p:
            chrome = os.environ.get("CHROME")
            browser = p.chromium.launch(
                executable_path=chrome,
                headless=True,
                args=["--disable-gpu"],
            )
            context = browser.new_context()
            page = context.new_page()
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.on("dialog", lambda d: d.accept())

            page.goto(base_url + "/")
            page.wait_for_selector("#loadExample", state="visible")

            page.click("#loadExample")
            expect(page.locator("#massSummary")).to_contain_text("saves")
            page.wait_for_selector("#workbenchRoute option", state="attached")
            route_detail = page.text_content("#workbenchRouteDetail") or ""
            assert "Earth" in route_detail and "Moon" in route_detail, route_detail
            assert page.locator("#compareTable tbody tr").count() >= 1

            page.select_option("#workbenchRoute", index=0)

            expect(page.locator("#transitScrub")).to_be_enabled()
            page.locator("#transitScrub").evaluate(
                "el => { el.value = '500'; el.dispatchEvent(new Event('input', { bubbles: true })); }"
            )
            clock = page.text_content("#transitClock") or ""
            half_days = page.evaluate(
                "() => (Number(window.AtlasFleetTools.getState().transit?.days) * 0.5).toFixed(1)"
            )
            assert half_days not in ("0.0", "NaN"), half_days
            assert f"T+{half_days}" in clock, f"{clock} expected T+{half_days}"

            custom = {"Robot": {"unit": 300, "support": 35, "daily": 0.1}, "CustomTest": {"unit": 100, "support": 200, "daily": 5}}
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
                json.dump(custom, f)
                profile_path = f.name
            try:
                builtin_count = page.locator("#profileList .workbench-profile").count()
                assert builtin_count == 3, f"Expected 3 builtin profiles, got {builtin_count}"
                page.set_input_files("#profileFile", profile_path)
                expect(page.locator("#profileList .workbench-profile")).to_have_count(4)
            finally:
                os.unlink(profile_path)

            with page.expect_download() as download_info:
                page.click("#exportBundle")
            download = download_info.value
            export_path = os.path.join(tmp, "atlas-export.json")
            download.save_as(export_path)
            with open(export_path, "r", encoding="utf-8") as f:
                parent_bundle = json.load(f)
            assert parent_bundle.get("hash")
            assert parent_bundle.get("plan", {}).get("sites")

            page.set_input_files("#bundleFile", export_path)
            expect(page.locator("#bundleStatus")).to_contain_text("Imported and verified")
            imported = page.evaluate("() => window.AtlasFleetTools.getState().bundle")
            assert imported["hash"] == parent_bundle["hash"]
            assert imported["plan"]["sites"] == parent_bundle["plan"]["sites"]

            page.select_option("#forkProfile", index=0)
            page.click("#forkBundle")
            expect(page.locator("#bundleStatus")).to_contain_text("Forked every site")
            child_bundle = page.evaluate("() => window.AtlasFleetTools.getState().bundle")
            assert child_bundle["parentHash"] == parent_bundle["hash"]
            assert child_bundle["hash"] != parent_bundle["hash"]

            page.reload()
            page.wait_for_selector("#loadExample", state="visible")
            expect(page.locator("#bundleHash")).to_contain_text(child_bundle["hash"])
            expect(page.locator('#profileList [data-profile="CustomTest"]')).to_have_count(1)
            reloaded = page.evaluate("() => window.AtlasFleetTools.getState().bundle")
            assert reloaded["hash"] == child_bundle["hash"], reloaded
            assert reloaded["parentHash"] == parent_bundle["hash"], reloaded
            page.click("#reopenScenario")
            # The child label also names its parent, so match the leading hash.
            expect(page.locator("#bundleHash")).to_contain_text("Hash " + parent_bundle["hash"])
            assert page.evaluate("AtlasFleetTools.getState().bundle") == parent_bundle
            page.select_option("#scenarioHistory", child_bundle["hash"])
            page.click("#reopenScenario")
            expect(page.locator("#bundleHash")).to_contain_text(child_bundle["hash"])

            child_path = os.path.join(tmp, "atlas-child.json")
            with open(child_path, "w", encoding="utf-8") as f:
                json.dump(child_bundle, f)
            page.set_input_files("#bundleFile", child_path)
            expect(page.locator("#bundleStatus")).to_contain_text("Imported and verified")
            imported_child = page.evaluate("() => window.AtlasFleetTools.getState().bundle")
            assert imported_child["hash"] == child_bundle["hash"]
            assert imported_child["parentHash"] == parent_bundle["hash"]

            page.reload()
            expect(page.locator("#bundleHash")).to_contain_text(child_bundle["hash"])
            expect(page.locator('#profileList [data-profile="CustomTest"]')).to_have_count(1)
            with page.expect_download() as exported:
                page.click("#exportBundle")
            assert json.loads(exported.value.path().read_text()) == child_bundle

            plan_before = page.evaluate(
                "() => JSON.parse(JSON.stringify(window.AtlasFleetTools.getState().plan))"
            )
            corrupt = dict(child_bundle)
            corrupt["hash"] = "0" * 64
            corrupt_path = os.path.join(tmp, "atlas-corrupt.json")
            with open(corrupt_path, "w", encoding="utf-8") as f:
                json.dump(corrupt, f)
            page.set_input_files("#bundleFile", corrupt_path)
            expect(page.locator("#bundleStatus")).to_contain_text("Import failed")
            plan_after = page.evaluate(
                "() => JSON.parse(JSON.stringify(window.AtlasFleetTools.getState().plan))"
            )
            assert plan_before == plan_after

            page.set_viewport_size({"width": 375, "height": 667})
            page.wait_for_timeout(100)
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth > window.innerWidth + 1 || "
                "document.body.scrollWidth > window.innerWidth + 1"
            )
            assert not overflow

            context.close()
            browser.close()

    if errors:
        raise AssertionError("Page errors:\n" + "\n".join(errors))


if __name__ == "__main__":
    main()
