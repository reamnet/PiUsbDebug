"""Optional Chromium end-to-end test. Run with the development venv."""

import json
import time

from .simulate_dashboard import simulate


def run():
    from playwright.sync_api import expect, sync_playwright

    with simulate(auth=True) as (url, config), sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        password = config.with_name("web-password").read_text().strip()
        credentials = {"username": "hwac", "password": password}
        context = browser.new_context(http_credentials=credentials, reduced_motion="reduce")
        page = context.new_page()
        page.set_default_timeout(7000)
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda req: requests.append(req.url) if "/api/motion-live" in req.url else None)
        page.goto(url)
        page.select_option('[name="pull_toggle_button"]', "G9")
        page.click('button.primary[form="settings"]')
        expect(page.locator('[name="pull_toggle_button"]')).to_have_value("G9")
        page.click("#motion-trace summary")
        page.fill('[name="capture_delay"]', "1")
        page.click("#motion-rolling")
        expect(page.locator("#motion-graph")).to_be_visible()
        page.select_option("#motion-graph-view", "reports")
        page.wait_for_function("Number(document.querySelector('#motion-graph-time').max) > 30")
        assert page.locator("#motion-graph-plot").evaluate("canvas => canvas.width > 100 && canvas.height > 100")
        assert len(requests) >= 2 and "cursor=" in requests[-1]
        expect(page.locator("#motion-graph-view")).to_have_value("reports")
        # A separate browser client can join without taking over the capture.
        viewer = browser.new_page(http_credentials=credentials, viewport={"width": 390, "height": 844})
        viewer.on("pageerror", lambda error: errors.append(str(error)))
        viewer.goto(url)
        viewer.click("#motion-trace summary")
        expect(viewer.locator("#motion-graph")).to_be_visible()
        viewer.select_option("#motion-graph-view", "vendor:G9")
        expect(page.locator("#motion-graph-view")).to_have_value("reports")
        viewer.close()
        page.click("#motion-trace summary")
        page.wait_for_timeout(300)
        count = len(requests)
        page.wait_for_timeout(1600)
        assert len(requests) == count
        # With every page closed the simulator must keep receiving reports.
        before = page.request.get(url + "/api/motion-live").json()
        page.close()
        assert not context.pages
        time.sleep(2)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        after = page.request.get(url + "/api/motion-live?cursor=" + before["cursor"]).json()
        assert not after["reset"] and after["last"] - before["last"] >= 35
        assert sum(row.get("reports", [0])[0] for row in after["bins"].values()) > 150
        page.click("#motion-trace summary")
        expect(page.locator("#motion-graph")).to_be_visible()
        page.click("#motion-stop")
        page.click("#motion-graph-load")
        with page.expect_download() as event:
            page.click("#motion-graph-download")
        data = json.loads(event.value.path().read_text())
        assert len(data["reports"]) > 300
        existing = context.new_page()
        existing.goto(url)
        expect(existing.locator("#access-warning")).to_be_hidden()
        page.goto(url + "/account")
        page.fill('form[action="/access"] [name="current_password"]', password)
        page.check('[name="isolated"]')
        page.click('[name="access"]')
        expect(existing.locator("#access-warning")).to_be_visible()
        existing.click('[value="pause"]')
        expect(existing.locator("#pull-status")).to_have_text("Automation paused")
        guest = browser.new_page()
        guest.goto(url)
        expect(guest.locator(".access-warning")).to_contain_text("Authentication disabled")
        guest.click('[value="pause"]')
        expect(guest.locator("#pull-status")).to_have_text("Automation paused")
        guest.goto(url + "/account")
        guest.fill('form[action="/access"] [name="current_password"]', password)
        guest.click('[name="access"]')
        assert guest.request.get(url + "/api/settings").status == 401
        expect(existing.locator("#access-warning")).to_be_hidden()
        page.goto(url)
        expect(page.locator("#connection")).to_contain_text("simulation")
        assert not errors, errors
        print("Chromium", browser.version, "passed live graph, reconnect, export, settings and access checks")
        browser.close()


if __name__ == "__main__":
    run()
