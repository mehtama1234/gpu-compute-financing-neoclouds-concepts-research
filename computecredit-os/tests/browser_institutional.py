"""Institutional workbench checks against the running API and production UI."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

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


def exercise_blind_draw_replay(
    browser,
    web,
    backend,
    recovery_receipt_bytes=None,
    servicing_receipt_bytes=None,
):
    """Exercise a synthetic second-officer replay and verify its sealed record."""
    deals = backend.get("/api/v1/deals").json()
    aster = next(item for item in deals if "Aster" in item["name"])
    deal_id = aster["id"]
    summaries = backend.get(f"/api/v1/deals/{deal_id}/draws").json()
    original_summary = next(
        item for item in summaries if item.get("prepared_by") == "demo fixture"
    )
    review_id = original_summary["id"]
    original = backend.get(
        f"/api/v1/deals/{deal_id}/draws/{review_id}"
    ).json()
    packet_response = backend.get(
        f"/api/v1/deals/{deal_id}/draws/{review_id}/replay-packet"
    )
    packet_response.raise_for_status()
    packet = packet_response.json()
    assert packet["source_status"] == "synthetic_fixture"
    assert all(set(rack) == {"rack", "order", "requested_cents"} for rack in packet["racks"])
    assert {rack["rack"]: rack["call"] for rack in original["racks"]} == {
        "A-01": "FUND",
        "A-02": "HOLD",
    }
    expected_citations = {
        rack["rack"]: {
            evidence_id
            for check in rack["checks"]
            for evidence_id in check["evidence_ids"]
        }
        for rack in original["racks"]
    }

    context = browser.new_context()
    reviewer = context.new_page()
    reviewer.goto(
        f"{web}/deals/{deal_id}/draws?mode=independent&review_id={review_id}"
    )
    expect(reviewer.get_by_role("heading", name="Independent draw replay")).to_be_visible()
    expect(reviewer.get_by_text("Synthetic fixture", exact=False)).to_be_visible()
    expect(reviewer.get_by_text("Recorded decision", exact=False)).to_have_count(0)
    expect(reviewer.get_by_text("Original call", exact=False)).to_have_count(0)
    for index, rack in enumerate(packet["racks"]):
        reviewer.get_by_label("Your call").nth(index).select_option("HOLD")
        reviewer.get_by_label("Your rationale").nth(index).fill(
            f"The frozen synthetic evidence supports a hold for {rack['rack']}."
        )
        sources = reviewer.locator("fieldset.panel").nth(index).locator(
            ".source input[type=checkbox]"
        )
        assert sources.count() > 0
        rack_documents = [
            document
            for document in packet["evidence"]
            if document["rack"] == rack["rack"]
        ]
        for source_index, source in enumerate(sources.all()):
            if rack_documents[source_index]["id"] in expected_citations[rack["rack"]]:
                source.check()
    reviewer.get_by_role("button", name="Submit independent replay").click()
    expect(reviewer.get_by_role("heading", name="Replay differs")).to_be_visible()
    expect(reviewer.get_by_text("A-01: call differs", exact=True)).to_be_visible()
    expect(reviewer.get_by_text("Server-recorded review time:", exact=False)).to_be_visible()
    reviewer.reload()
    expect(reviewer.get_by_role("heading", name="Replay differs")).to_be_visible()
    saved = backend.get(
        f"/api/v1/deals/{deal_id}/draws/{review_id}/independent-review"
    ).json()
    assert saved["recorded"] is True
    assert saved["reviewer"] != original["prepared_by"]
    assert saved["session_id"] and saved["session_started_at"]
    assert saved["elapsed_seconds"] is not None
    assert saved["racks"][0]["cited_evidence_ids"]
    duplicate = backend.post(
        f"/api/v1/deals/{deal_id}/draws/{review_id}/independent-review",
        json={key: saved[key] for key in ("racks", "fund_cents", "hold_cents")},
    )
    assert duplicate.status_code == 409

    seal = backend.post(f"/api/v1/deals/{deal_id}/facility-files", json={})
    seal.raise_for_status()
    artifact = backend.get(
        f"/api/v1/deals/{deal_id}/facility-files/{seal.json()['id']}"
    ).json()
    replay = next(
        entry
        for draw in artifact["record"]["draws"]
        for entry in draw.get("independent_replays", [])
        if entry["id"] == saved["id"]
    )
    assert replay["data"]["original_packet_sha256"] == original["packet_sha256"]
    expected_differences = []
    original_by_rack = {rack["rack"]: rack for rack in original["racks"]}
    replay_total = sum(rack["requested_cents"] for rack in original["racks"])
    for rack in packet["racks"]:
        expected = original_by_rack[rack["rack"]]
        if expected["call"] != "HOLD":
            expected_differences.append({"rack": rack["rack"], "field": "call"})
        required_actions = sorted(
            check["name"] for check in expected["checks"] if not check["passed"]
        )
        if required_actions:
            expected_differences.append(
                {"rack": rack["rack"], "field": "required_actions"}
            )
    original_fund = original["fund_cents"]
    original_hold = original["hold_cents"]
    replay_fund = 0
    replay_hold = replay_total
    if replay_fund != original_fund:
        expected_differences.append({"field": "fund_cents"})
    if replay_hold != original_hold:
        expected_differences.append({"field": "hold_cents"})
    assert replay["data"]["differences"] == expected_differences

    with tempfile.TemporaryDirectory(prefix="computecredit-blind-replay-") as directory:
        artifact_path = Path(directory) / "synthetic-facility.json"
        artifact_path.write_text(json.dumps(artifact), encoding="utf-8")
        command = [sys.executable, "-m", "packages.reviewer.verify", str(artifact_path)]
        servicing_receipt_path = None
        if servicing_receipt_bytes is not None:
            servicing_receipt_path = Path(directory) / "synthetic-servicing-receipt.bin"
            servicing_receipt_path.write_bytes(servicing_receipt_bytes)
            servicing_receipt_digest = hashlib.sha256(
                servicing_receipt_bytes
            ).hexdigest()
            command.extend(
                [
                    "--receipt-record",
                    f"{servicing_receipt_digest}={servicing_receipt_path}",
                ]
            )
        if recovery_receipt_bytes is not None:
            receipt_path = Path(directory) / "synthetic-recovery-receipt.bin"
            receipt_path.write_bytes(recovery_receipt_bytes)
            receipt_digest = hashlib.sha256(recovery_receipt_bytes).hexdigest()
            command.extend(["--recovery-receipt", f"{receipt_digest}={receipt_path}"])
        verified = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert verified.returncode == 0, verified.stderr
        assert json.loads(verified.stdout)["independent_replays"] >= 1

        tampered = json.loads(artifact_path.read_text(encoding="utf-8"))
        tampered_replay = next(
            entry
            for draw in tampered["record"]["draws"]
            for entry in draw.get("independent_replays", [])
            if entry["id"] == saved["id"]
        )
        tampered_replay["data"]["matches_original"] = True
        canonical = json.dumps(
            tampered["record"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        tampered["sha256"] = hashlib.sha256(canonical).hexdigest()
        tampered_path = Path(directory) / "tampered-facility.json"
        tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
        tampered_command = [
            sys.executable,
            "-m",
            "packages.reviewer.verify",
            str(tampered_path),
        ]
        if servicing_receipt_path is not None:
            tampered_command.extend(
                [
                    "--receipt-record",
                    f"{servicing_receipt_digest}={servicing_receipt_path}",
                ]
            )
        if recovery_receipt_bytes is not None:
            tampered_command.extend(
                ["--recovery-receipt", f"{receipt_digest}={receipt_path}"]
            )
        rejected = subprocess.run(
            tampered_command,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert rejected.returncode != 0
        assert "Independent replay comparison outcome differs" in rejected.stderr

    context.close()
    print(
        "PASS synthetic blind replay, persistence, duplicate rejection, sealed verification and tamper rejection",
        flush=True,
    )
