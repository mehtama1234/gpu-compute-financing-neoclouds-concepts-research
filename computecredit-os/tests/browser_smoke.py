import os
from pathlib import Path
from urllib.request import urlopen
import json
from playwright.sync_api import sync_playwright

web = os.getenv("CREDIT_WEB", "http://localhost:3000")
api = os.getenv("CREDIT_API", "http://localhost:8000")
deals = json.load(urlopen(api + "/api/v1/deals"))
deal = next(d for d in deals if d.get("case_id"))
with sync_playwright() as p:
    executable = os.getenv("BROWSER_EXECUTABLE")
    browser = p.chromium.launch(executable_path=executable, headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 980})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on(
        "response",
        lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 500 else None,
    )
    for route, marker in [
        ("/", "Financing exposures"),
        ("/deals/" + deal["id"], "Capital stack simulator"),
        ("/collateral", "Adverse scenarios"),
        ("/radar", "Early-warning signals"),
        ("/recovery/" + deal["case_id"], "UCC-1 serial reconciliation"),
        ("/oracle", "Rental & resale divergence"),
    ]:
        response = page.goto(web + route, wait_until="domcontentloaded", timeout=60000)
        assert response.ok, route
        page.get_by_text(marker, exact=True).first.wait_for(timeout=30000)
        if route == "/oracle":
            page.get_by_role("button", name="Build submission").click()
            page.locator("pre").filter(has_text="ready for underwriting").wait_for()
        if route == "/radar":
            page.get_by_text("Streaming", exact=True).wait_for()
        if route.startswith("/deals"):
            page.get_by_text("SPV loan", exact=True).wait_for()
        if route.startswith("/recovery"):
            page.get_by_role("button", name="Escrow approval").click()
            page.locator("dialog[open]").wait_for()
            page.get_by_role("button", name="Close", exact=True).click()
        print("PASS", route, flush=True)
    assert not errors, errors
    print(
        "PASS: no browser console errors, page errors or HTTP 5xx responses", flush=True
    )
    browser.close()
