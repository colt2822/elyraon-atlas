import os
os.environ["ATLAS_PROVIDER"] = "offline"
os.environ.pop("ATLAS_NETWORK_URL", None)

from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from network_browser import network_server


def main():
    errors, requests, blocked = [], [], []

    def on_pageerror(e):
        errors.append(str(e))

    def on_dialog(d):
        d.accept()

    with network_server() as url, sync_playwright() as p:
        base = urlsplit(url)

        def on_route(route):
            req = route.request
            u = req.url
            requests.append(u)
            parts = urlsplit(u)
            if parts.scheme in ("blob", "data"):
                route.continue_()
                return
            if (
                parts.scheme == base.scheme
                and parts.hostname == base.hostname
                and parts.port == base.port
            ):
                route.continue_()
                return
            blocked.append(u)
            route.abort()

        browser = p.chromium.launch(
            executable_path=os.environ["CHROME"],
            headless=True,
            args=["--disable-gpu", "--renderer-process-limit=1"],
        )
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        page.route("**/*", on_route)
        page.on("pageerror", on_pageerror)
        page.on("dialog", on_dialog)

        page.goto(url + "/solar")
        page.click("#loadExample")
        assert page.eval_on_selector("#aiPrompt", "el => el.readOnly") is True
        prompt = page.input_value("#aiPrompt")
        assert prompt.strip()
        assert "kg" in prompt.lower()
        assert "Delta-v input" not in prompt
        assert page.locator("#aiCopy").is_enabled()
        options = [o.strip() for o in page.locator("#aiTarget option").all_text_contents()]
        for needed in ("Astra", "Fable", "Neon"):
            assert needed in options, options
        assert any("Other" in o for o in options), options
        assert "Earth 400 km" not in prompt
        assert "Moon surface base" not in prompt

        page.goto(url + "/discovery")
        page.click("#run")
        page.wait_for_function(
            "() => { const e = document.querySelector('#runName'); return e && e.textContent.includes('#1'); }"
        )
        page.select_option("#assistant", "Neon")
        page.click("#prepare")
        page.wait_for_function(
            "() => { const e = document.querySelector('#subPrompt'); return e && e.value.includes('Pairs:'); }"
        )
        sub = page.input_value("#subPrompt").lower()
        assert "holdout" not in sub and "seed" not in sub
        page.fill("#subReply", "[[0],[2,5],[1,8]]")
        page.click("#subScore")
        page.wait_for_function(
            "() => { const e = document.querySelector('#runName'); return e && e.textContent.includes('#2'); }"
        )
        assert "Neon" in page.inner_text("#checks")
        reply = page.input_value("#subReply").strip()
        assert reply in ("", "[]"), reply
        assert "Replay of" not in page.locator("#message").first.inner_text()
        page.click("#replay")
        page.wait_for_function(
            "() => { const e = document.querySelector('#runName'); return e && e.textContent.includes('#3'); }"
        )
        assert "Replay of #2" in page.inner_text("#message")

        assert not any("/ask" in u for u in requests), [u for u in requests if "/ask" in u]
        assert not blocked, blocked
        assert not errors, errors

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(url + "/solar")
        page.click("#loadExample")
        dims = page.evaluate("""() => {
            const ta = document.querySelector('#aiPrompt');
            if (!ta) return null;
            const panel = ta.closest('[class*=panel]') || ta.parentElement;
            const tr = ta.getBoundingClientRect();
            const pr = panel.getBoundingClientRect();
            return {tw: tr.width, pw: pr.width, vw: window.innerWidth};
        }""")
        assert dims is not None, "no textarea"
        assert dims["tw"] <= dims["vw"] + 1, dims
        assert dims["tw"] <= dims["pw"] + 2, dims

        ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
