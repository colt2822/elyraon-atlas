"""Run with the project interpreter and Playwright Chromium installed."""
import json
import os
from playwright.sync_api import expect, sync_playwright
from network_browser import network_server


def exercise(page, url):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    page.goto(url + "/lab")
    expect(page.locator("#kinds button")).to_have_count(5)
    page.click('[data-kind="workflow"]')
    for phase in ("hypotheses", "simulate", "check", "perturb", "archive", "revise"):
        page.click("#step")
        expect(page.locator("#status")).to_contain_text("Next node · " + phase)
    for kind, n in (("workflow", 3), ("settlement", 200), ("orbit", 3), ("mars", 12)):
        page.click(f'[data-kind="{kind}"]')
        page.click("#run")
        expect(page.locator("#status")).to_have_text("Done.")
        expect(page.locator("#rows tr")).to_have_count(n + 1)
    # Observe actual canvas strokes, including their projected endpoints.
    page.add_init_script("""
      const ctx = CanvasRenderingContext2D.prototype;
      for (const method of ['arc','moveTo','lineTo','stroke']) {
        const original = ctx[method];
        ctx[method] = function(...args) {
          if (this.canvas.id === 'map') {
            if (method === 'stroke') {
              if (this.strokeStyle === '#57ffda') window.marker = this._arc;
              if (this.lineWidth === 1.25 && this.getLineDash().length)
                window.segment = [this._moveTo, this._lineTo];
            } else this['_'+method] = args.slice(0,2);
          }
          return original.apply(this,args);
        }
      }
    """)
    page.goto(url + "/solar")
    if page.evaluate("navigator.maxTouchPoints"):
        page.tap("#loadExample")
    else:
        page.click("#loadExample")
    expect(page.locator("#bodies button")).to_have_count(9)
    expect(page.locator("#transitScrub")).to_be_enabled()
    plan = page.evaluate("atlasFleet.getPlan()")
    for value in (0, 500, 1000, 1000, 250, 1000, 0):
        marker, segment, delivered = page.locator("#transitScrub").evaluate("""(el,v)=>{
          window.marker = null;
          el.value=v;
          el.dispatchEvent(new Event('input',{bubbles:true}));
          return [window.marker, window.segment, AtlasFleetTools.getState().time.delivered]
        }""", value)
        assert marker and segment and segment[0] != segment[1]
        if value in (0, 1000):
            assert marker == segment[value // 1000]
        else:
            assert marker not in segment
        assert delivered == (1000 if value == 1000 else 0)
        assert page.evaluate("atlasFleet.getPlan()") == plan
    page.click("#transitPlay")
    expect(page.locator("#transitState")).to_contain_text("In transit")
    page.locator("#transitScrub").press("End")
    expect(page.locator("#transitState")).to_contain_text("Arrived")
    page.reload()
    expect(page.locator("#transitState")).to_contain_text("At departure")
    assert page.evaluate("atlasFleet.getPlan()") == plan
    expect(page.locator("#bodies button")).to_have_count(9)
    canvas = page.locator("#map")
    canvas.scroll_into_view_if_needed()
    box = canvas.bounding_box()
    x, y = box["x"] + box["width"] * .45, box["y"] + box["height"] * .5
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 50, y + 10, steps=4)
    page.mouse.move(x, y, steps=4)
    page.mouse.up()
    expect(page.locator("#fleetPanel")).to_be_hidden()
    for index, name in enumerate(("Earth", "Moon")):
        px, py = page.evaluate("window.segment")[index]
        if page.evaluate("navigator.maxTouchPoints"):
            canvas.tap(position=dict(x=px, y=py))
        else:
            canvas.click(position=dict(x=px, y=py))
        expect(page.locator("#fleetTitle")).to_contain_text(name)
        page.click("#fleetClose")
    canvas.click(position=dict(x=box["width"] * .23, y=box["height"] * .33))
    expect(page.locator("#fleetTitle")).to_contain_text("Waypoint")
    page.click("#fleetClose")
    with page.expect_download() as download:
        page.click("#exportBundle")
    bundle = json.loads(download.value.path().read_text())
    bundle["hash"] = "0" * 64
    saved = page.evaluate("localStorage.getItem('atlas.network.v1')")
    page.set_input_files("#bundleFile", dict(name="bad.json", mimeType="application/json",
                                             buffer=json.dumps(bundle).encode()))
    expect(page.locator("#bundleStatus")).to_contain_text("Import failed")
    assert page.evaluate("localStorage.getItem('atlas.network.v1')") == saved
    assert page.evaluate("atlasFleet.getPlan()") == plan
    exercise_tabs(page, url)
    assert not errors, errors


def exercise_tabs(page, url):
    peer = page.context.new_page()
    errors = []
    peer.on("pageerror", lambda error: errors.append(str(error)))
    peer.goto(url + "/solar")
    expect(peer.locator("#transitScrub")).to_be_enabled()
    for editor, name in ((page, "Old draft"), (peer, "Newer station")):
        editor.evaluate("atlasFleet.show(atlasFleet.getPlan().sites[0].id)")
        editor.fill('#fleetForm [data-name="name"]', name)
    peer.click("#fleetForm button")
    expect(peer.locator("#fleetTitle")).to_contain_text("Newer station")
    # Wait for the storage event before saving the old draft.
    expect(page.locator("#workbenchRouteDetail")).to_contain_text("Newer station")
    snapshot = """() => [localStorage.getItem('atlas.network.v1'),
                         localStorage.getItem('atlas.network.v1.rev'), atlasFleet.getPlan()]"""
    saved = peer.evaluate(snapshot)
    with page.expect_event("dialog") as event:
        page.click("#fleetForm button")
    assert "changed" in event.value.message
    assert page.evaluate(snapshot) == saved
    page.click(".fleet-ship-form button")
    assert page.evaluate(snapshot) == saved
    page.click("#fleetRoutes button")
    expect(page.locator("#fleetRoutes .atlas-error")).to_contain_text("changed")
    assert page.evaluate(snapshot) == saved
    page.reload()
    expect(page.locator("#transitScrub")).to_be_enabled()
    assert page.evaluate(snapshot) == saved
    peer.close()
    assert not errors, errors


if __name__ == "__main__":
    with network_server() as url, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROME"))
        for mobile in (False, True):
            # The second-tab check needs a context that allows more than one page.
            context = browser.new_context(viewport=dict(width=375 if mobile else 1280, height=800),
                                          has_touch=mobile, reduced_motion="reduce")
            exercise(context.new_page(), url)
            context.close()
        browser.close()
