"""Institutional workbench checks against the running API and production UI."""

from playwright.sync_api import expect


def exercise_institutional_workflows(page, web, backend):
    response = backend.post("/api/v1/deals", json={
        "name": "Zeta Institutional Review", "principal": 4_000_000,
        "annual_revenue": 2_000_000, "tenor_months": 36, "rate": 0.1,
    })
    response.raise_for_status()
    deal_id = response.json()["id"]
    base = f"/api/v1/deals/{deal_id}"
    seal = backend.post(base + "/facility-files", json={})
    seal.raise_for_status()
    file_id = seal.json()["id"]

    page.goto(f"{web}/deals/{deal_id}")
    expect(page.get_by_label("Active deal")).to_have_value(deal_id)
    page.get_by_role("link", name="Radar").click()
    expect(page.get_by_label("Active deal")).to_have_value(deal_id)
    pending = page.get_by_text("Status: PENDING_COSIGN", exact=False)
    final = page.get_by_text("Status: ATTESTED_FINAL", exact=False)
    expect(pending).to_be_visible()
    page.get_by_role("button", name="Co-sign (Trustee)").click()
    expect(final).to_be_visible()
    page.reload()
    expect(final).to_be_visible()
    expect(page.get_by_role("button", name="Co-sign (Trustee)")).to_have_count(0)
    packet = backend.get(f"{base}/facility-files/{file_id}").json()
    assert packet["sha256"] == seal.json()["sha256"]
    assert {a["signer_role"] for a in packet["attestations"]} == {"credit_officer", "trustee"}
    print("PASS co-signature survives reload on the same sealed file", flush=True)

    for name in ("Base Case", "AI Winter (-35% Spot)", "Power & Utilization Shock"):
        page.get_by_role("button", name=name, exact=True).click()
        result = page.locator("p").filter(has=page.get_by_text(name, exact=True))
        expect(result).to_contain_text("Portfolio LTV")
        expect(result).to_contain_text("Projected loss $")
    print("PASS all portfolio stress presets", flush=True)

    readiness = page.get_by_text("Readiness:", exact=False)
    expect(readiness).to_contain_text("0/5 rails")
    page.get_by_role("button", name="Register 48h backup operator").click()
    expect(readiness).to_contain_text("1/5 rails")
    page.get_by_role("button", name="Bind non-captive RVI").click()
    expect(readiness).to_contain_text("2/5 rails (40%) · Closing gate: HOLD")
    print("PASS step-in SLA and RVI binding preserve remaining closing conditions", flush=True)

    simulate = page.get_by_role("button", name="Simulate telemetry breach")
    simulate.click()
    expect(page.get_by_text("CURE_WINDOW_OPEN · Shortfall", exact=False)).to_be_visible()
    page.get_by_role("button", name="Record full cure").click()
    expect(page.get_by_text("CURED · Shortfall $0.00", exact=False)).to_be_visible()
    simulate.click()
    page.get_by_role("button", name="Escalate to default recovery").click()
    expect(page.get_by_text("ESCALATED_TO_DEFAULT · Shortfall", exact=False)).to_be_visible()
    expect(page.get_by_text("Recovery $1,414,000.00", exact=False)).to_contain_text("Loss $2,586,000.00")
    notices = backend.get(base + "/covenants/breaches").json()
    escalated, cured = notices
    assert cured["remaining_shortfall_cents"] == 0 and cured["status"] == "CURED"
    page.reload()
    page.get_by_role("link", name="Recovery", exact=True).click()
    expect(page).to_have_url(f"{web}/recovery/{escalated['recovery_case_id']}")
    expect(page.get_by_text("UCC-1 serial reconciliation", exact=True)).to_be_visible()
    print("PASS full cure and independent default waterfall linked to recovery", flush=True)
