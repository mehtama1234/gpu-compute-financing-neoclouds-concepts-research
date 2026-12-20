import os
import re
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import parse_qs, urlparse
import json
import sys
import httpx
from playwright.sync_api import sync_playwright

# Executing this file by path puts ``tests/`` at sys.path[0].  Keep the
# application package imports below resolvable in CI and local smoke runs.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from browser_institutional import (
    exercise_blind_draw_replay,
    exercise_institutional_workflows,
)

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
    page.on(
        "console",
        lambda m: errors.append(m.text)
        if m.type == "error" and not m.text.startswith("Failed to load resource:")
        else None,
    )

    def capture_failed_response(response):
        path = urlparse(response.url).path
        # An absent distribution plan is the expected first-use state for a
        # remittance. Keep the API's precise 404 contract, but check every
        # other failed response with its URL rather than Chromium's generic
        # console message.
        expected_absent_plan = (
            response.status == 404
            and re.search(r"/remittances/\d+/distribution-plan$", path)
        )
        if response.status >= 400 and not expected_absent_plan:
            errors.append(f"{response.status} {response.url}")

    page.on("response", capture_failed_response)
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
        if route == "/":
            for workflow in [
                "Origination & underwriting",
                "Draws & servicing",
                "Collateral & monitoring",
                "Recovery & disposition",
                "ABS collection & payout",
                "Market data & oracle",
            ]:
                page.get_by_role("heading", name=workflow, exact=True).wait_for()
        if route == "/radar":
            page.get_by_role("status").filter(
                has_text="Telemetry freshness:"
            ).wait_for(timeout=30000)
            page.get_by_text(
                "Timestamp freshness does not authenticate the source or reading.",
                exact=False,
            ).wait_for(timeout=30000)
        if route == "/oracle":
            page.get_by_text(
                "Rental source status: SYNTHETIC SCENARIO", exact=True
            ).wait_for()
            page.get_by_text(
                "Resale source status: SYNTHETIC SCENARIO", exact=True
            ).wait_for()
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
    aster = next(d for d in deals if "Aster" in d["name"])
    page.goto(web + "/deals/" + aster["id"])
    page.get_by_role("link", name="Draw review").click()
    reviews = json.load(urlopen(api + "/api/v1/deals/" + aster["id"] + "/draws"))
    demo = next(r for r in reviews if r["prepared_by"] == "demo fixture")
    page.get_by_label("Saved review").select_option(demo["id"])
    page.get_by_label("Independent reviewer link").wait_for()
    page.wait_for_function(
        "reviewId => new URL(document.querySelector('[aria-label=\\\"Independent reviewer link\\\"]').value).searchParams.get('review_id') === reviewId",
        arg=demo["id"],
    )
    handoff_href = page.get_by_label("Independent reviewer link").input_value()
    handoff_query = parse_qs(urlparse(handoff_href).query)
    assert handoff_query == {"mode": ["independent"], "review_id": [demo["id"]]}
    reviewer_context = browser.new_context()
    replay_reviewer = reviewer_context.new_page()
    response = replay_reviewer.goto(handoff_href, wait_until="domcontentloaded")
    assert response and response.ok
    replay_reviewer.get_by_role("heading", name="Independent draw replay").wait_for()
    replay_reviewer.get_by_role("button", name="Submit independent replay").wait_for()
    assert replay_reviewer.get_by_role("heading", name="Replay matches").count() == 0
    reviewer_context.close()
    page.get_by_role("button", name="A-02", exact=True).click()
    held = page.get_by_role("row").filter(has=page.get_by_role("button", name="A-02"))
    assert "750,000" in held.inner_text() and "HOLD" in held.inner_text()
    funded = page.get_by_role("row").filter(has=page.get_by_role("button", name="A-01"))
    assert "1,250,000" in funded.inner_text() and "FUND" in funded.inner_text()
    conflict = page.get_by_role("table", name="Source conflicts")
    assert (
        "2026-11-30" in conflict.inner_text() and "2026-12-15" in conflict.inner_text()
    )
    conflict.locator("summary").filter(has_text="Extension discussion").click()
    conflict.get_by_text("We can discuss", exact=False).wait_for()
    page.locator("details.source summary").filter(
        has_text="Extension discussion"
    ).click()
    page.locator("mark:visible").filter(has_text="yet to be signed").wait_for()
    with page.expect_download() as downloaded:
        page.get_by_role("button", name="Export evidence packet").click()
    packet = json.loads(Path(downloaded.value.path()).read_text(encoding="utf-8"))
    assert packet["hold_cents"] == 75_000_000
    assert packet["fund_cents"] == 125_000_000 and len(packet["evidence"]) == 7
    facility = (
        page.locator("section")
        .filter(
            has=page.get_by_role("heading", name="Facility authorization", exact=True)
        )
        .last
    )
    facility.get_by_text("Available before decision", exact=True).wait_for()
    assert (
        "$1,500,000.00"
        in facility.get_by_role("row", name="Available before decision").inner_text()
    )
    assert (
        "$250,000.00"
        in facility.get_by_role("row", name="Available after decision").inner_text()
    )
    if not facility.get_by_role("heading", name="Recorded authorization").count():
        facility.get_by_label("Officer decision").select_option("hold")
        assert (
            "$0.00"
            in facility.get_by_role(
                "row", name="Reserved by this decision"
            ).inner_text()
        )
        assert (
            "$1,500,000.00"
            in facility.get_by_role("row", name="Available after decision").inner_text()
        )
        facility.get_by_label("Officer decision").select_option("reserve")
        facility.get_by_label("Decision rationale").fill(
            "Verified opening statement and rack evidence."
        )
        facility.get_by_role("button", name="Record authorization").click()
    facility.get_by_role("heading", name="Recorded authorization").wait_for()
    page.reload()
    page.get_by_label("Saved review").select_option(demo["id"])
    page.get_by_role("heading", name="Recorded authorization").wait_for()
    print(
        "PASS facility reconciliation, reservation and frozen authorization", flush=True
    )
    print("PASS rack draw, evidence inspection and export", flush=True)
    servicing = (
        page.locator("section")
        .filter(
            has=page.get_by_role("heading", name="Rack servicing ledger", exact=True)
        )
        .last
    )
    servicing.get_by_role("table", name="Current facility balances").wait_for()
    state_url = (
        api + "/api/v1/deals/" + aster["id"] + "/draws/" + demo["id"] + "/servicing"
    )
    initial = json.load(urlopen(state_url))
    final_capacity = (
        "$900,000.00" if initial["redraw_policy"] == "revolving" else "$500,000.00"
    )
    for kind, amount, expected in [
        ("book", "1000000.00", "$250,000.00"),
        ("release", "250000.00", "$500,000.00"),
        ("repay", "400000.00", final_capacity),
    ]:
        ref = "SMOKE-A01-" + kind
        if any(e["reference"] == ref for e in initial["history"]):
            continue
        servicing.get_by_label("Servicing action").select_option(kind)
        servicing.get_by_label("Posting amount USD").fill(amount)
        servicing.get_by_label("Posting reference").fill(ref)
        assert (
            expected
            in servicing.get_by_text("Available capacity after posting:").inner_text()
        )
        servicing.get_by_role("button", name="Post servicing event").click()
        servicing.get_by_role("listitem").filter(has_text=ref).wait_for()
        assert (
            expected
            in servicing.get_by_role("row", name="Available capacity").inner_text()
        )
    page.reload()
    page.get_by_label("Saved review").select_option(demo["id"])
    repayment_item = servicing.get_by_role("listitem").filter(
        has_text="SMOKE-A01-repay"
    )
    repayment_item.wait_for()
    if repayment_item.get_by_label(
        "Custodian credential or gateway assertion"
    ).count():
        servicing_receipt_bytes = (
            b"browser synthetic servicing receipt; not settlement evidence\n"
        )
        receipt_digest = hashlib.sha256(servicing_receipt_bytes).hexdigest()
        repayment_item.get_by_label(
            "Custodian credential or gateway assertion"
        ).fill("browser-one")
        repayment_item.get_by_label("Receipt reference").fill(
            "BROWSER-SERVICING-RECEIPT-1"
        )
        repayment_item.get_by_label("Settlement source identity").fill(
            "SYNTHETIC-TEST-SOURCE"
        )
        repayment_item.get_by_label("Settlement source authority").fill(
            "SYNTHETIC-TEST-FIXTURE"
        )
        repayment_item.get_by_label("Receipt artifact SHA-256").fill(receipt_digest)
        repayment_item.get_by_label("Settled at").fill(
            (datetime.now().astimezone() - timedelta(hours=1)).strftime(
                "%Y-%m-%dT%H:%M"
            )
        )
        repayment_item.get_by_role(
            "button", name="Record independent receipt review"
        ).click()
    repayment_item.get_by_text(
        "SECOND-PERSON RECEIPT REVIEW RECORDED", exact=False
    ).wait_for()
    repayment_item.get_by_text("LEGACY UNSIGNED REVIEW CLAIM", exact=True).wait_for()
    assert (
        final_capacity
        in servicing.get_by_role("row", name="Available capacity").inner_text()
    )
    assert (
        "$600,000.00"
        in servicing.get_by_role(
            "table", name="Racks on this authorization"
        ).inner_text()
    )
    print(
        "PASS book, release, repay, capacity preview and persistent receipt history",
        flush=True,
    )
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from packages.servicing.disbursement_authorization import (
        MANIFEST_FORMAT,
        TRUST_FORMAT,
        authorization_statement,
        canonical_json,
    )

    disbursement_statement_reference = (
        "SMOKE-DISBURSEMENT-" + datetime.now().astimezone().strftime("%Y%m%d%H%M%S")
    )
    disbursement_csv = (
        "line_reference,payment_reference,payment_amount_cents,posting_reference,rack,allocated_cents,paid_at\n"
        "SMOKE-DISBURSEMENT-LINE,SMOKE-WIRE-001,100000000,SMOKE-A01-book,A-01,100000000,"
        + datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        + "\n"
    )
    disbursement_digest = hashlib.sha256(disbursement_csv.encode()).hexdigest()
    source_signing_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    source_public_key = source_signing_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    source_key_id = hashlib.sha256(source_public_key).hexdigest()[:16]
    authorization_date = datetime.now(timezone.utc).date()
    source_authorization_manifest = {
        "format": MANIFEST_FORMAT,
        "evidence_classification": "PARTNER_AUTHORIZED",
        "facility_reference": aster["id"],
        "source_system": "SYNTHETIC-BANK-SOURCE",
        "source_snapshot_sha256": disbursement_digest,
        "snapshot_at": datetime.now(timezone.utc).isoformat(),
        "statement_reference": disbursement_statement_reference,
        "statement_csv_sha256": disbursement_digest,
        "authorization_reference": "SMOKE-AUTHORIZATION-001",
        "authorization_sha256": hashlib.sha256(b"synthetic authorization fixture").hexdigest(),
        "authorization_claims": {
            "authorization_reference": "SMOKE-AUTHORIZATION-001",
            "grantor_reference": "SYNTHETIC-BANK-ENTITY",
            "recipient_reference": "SYNTHETIC-LENDER-ENTITY",
            "facility_reference": aster["id"],
            "source_system": "SYNTHETIC-BANK-SOURCE",
            "effective_on": (authorization_date - timedelta(days=1)).isoformat(),
            "valid_until": (authorization_date + timedelta(days=365)).isoformat(),
            "permitted_uses": ["draw_disbursement_reconciliation"],
        },
        "authorization_attestation": {
            "key_id": source_key_id,
            "signer_reference": "synthetic-bank-exporter",
            "signature": "0" * 128,
        },
    }
    source_authorization_manifest["authorization_attestation"]["signature"] = (
        source_signing_key.sign(canonical_json(authorization_statement(source_authorization_manifest))).hex()
    )
    disbursement_trust_bundle = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": source_key_id,
            "signer_reference": "synthetic-bank-exporter",
            "source_system": "SYNTHETIC-BANK-SOURCE",
            "public_key_hex": source_public_key.hex(),
            "status": "active",
        }],
    }
    servicing.get_by_label("Statement reference").fill(disbursement_statement_reference)
    servicing.get_by_label("Source identity").fill("SYNTHETIC-BANK-SOURCE")
    servicing.get_by_label("Declared authority basis").fill("SYNTHETIC-SMOKE-FIXTURE")
    servicing.get_by_label(
        "Statement importer custodian credential or gateway assertion"
    ).fill("browser-one")
    servicing.get_by_label("Payment allocation CSV").fill(disbursement_csv)
    servicing.get_by_label("Optional signed source authorization manifest JSON").fill(
        json.dumps(source_authorization_manifest)
    )
    servicing.get_by_role("button", name="Reconcile disbursement statement").click()
    servicing.get_by_text(
        "Disbursement statement reconciled and saved as an immutable observation.", exact=True
    ).wait_for()
    servicing.get_by_text(
        "AUTHORIZATION_SIGNATURE_NOT_CHECKED", exact=False
    ).wait_for()
    print("PASS signed disbursement intake remains unchecked in operator UI", flush=True)

    page.get_by_role("button", name="New draw").click()
    page.get_by_label("Draw reference").fill("Browser smoke")
    page.get_by_label("Decision date").fill("2020-11-20")
    page.get_by_label("Rack ID").fill("SMOKE-RACK")
    page.get_by_label("Order reference").fill("SAMPLE-ORDER")
    page.get_by_label("Requested USD").fill("12.34")
    page.get_by_label("Preparer decision rationale for SMOKE-RACK").fill(
        "No supporting evidence is recorded for this rack."
    )
    page.get_by_role("button", name="Evaluate and save").click()
    row = page.get_by_role("row").filter(
        has=page.get_by_role("button", name="SMOKE-RACK")
    )
    row.wait_for()
    assert "HOLD" in row.inner_text() and "$12.34" in row.inner_text()
    page.get_by_label("Saved review").select_option(demo["id"])
    page.get_by_role("button", name="A-02", exact=True).wait_for()
    print("PASS prepare a new draw and reopen the original", flush=True)
    # Reconcile the same three receipts, then hand the sealed file to another browser context.
    import subprocess
    import sys
    from datetime import datetime, timezone

    facility_statement = page.locator("section").filter(
        has=page.get_by_role("heading", name="Statement reconciliation", exact=True)
    ).last
    ref = "SMOKE-STATEMENT-" + datetime.now(timezone.utc).date().isoformat()
    page.get_by_text("Import lender statement", exact=True).click()
    facility_statement.get_by_label("Statement reference", exact=True).fill(ref)
    facility_statement.get_by_label("Statement CSV", exact=True).fill(
        "reference,rack,action,amount_cents\nSMOKE-A01-book,A-01,book,100000000\nSMOKE-A01-release,A-01,release,25000000\nSMOKE-A01-repay,A-01,repay,39990000\n"
    )
    page.get_by_role("button", name="Compare statement").click()
    table = page.get_by_role("table", name="Reconciled statement lines")
    discrepancy = table.get_by_role("row").filter(has_text="SMOKE-A01-repay")
    discrepancy.wait_for()
    assert (
        "$100.00" in discrepancy.inner_text()
        and "Amount differs" in discrepancy.inner_text()
    )
    discrepancy.get_by_role("button", name="SMOKE-A01-repay").click()
    lineage = page.get_by_label("Repayment source and decision links")
    lineage.get_by_text("No unique declared conversion-manifest row", exact=False).wait_for()
    decision_link = lineage.get_by_role("link", name="Open associated draw decision")
    assert "/draws?review_id=" in (decision_link.get_attribute("href") or "")
    if page.get_by_label("Exception disposition").count():
        page.get_by_label("Exception disposition").select_option("escalated")
        page.get_by_label("Confirmed recovery trigger").select_option(
            "hardware_damage"
        )
        page.get_by_label("Supporting evidence reference").fill(
            "Simulated default notice N-17"
        )
        page.get_by_label("Officer rationale", exact=True).fill(
            "Default independently confirmed in the simulated notice; retain the disputed repayment line."
        )
        page.get_by_role("button", name="Record disposition").click()
    statements = json.load(
        urlopen(api + "/api/v1/deals/" + aster["id"] + "/statements")
    )
    statement = next(
        doc
        for doc in statements
        if any(line["reference"] == "SMOKE-A01-repay" for line in doc["lines"])
    )
    exception = next(
        line for line in statement["lines"] if line["reference"] == "SMOKE-A01-repay"
    )
    if exception["disposition"] is None:
        with httpx.Client(base_url=api, timeout=15) as backend:
            backend.post(
                api
                + "/api/v1/deals/"
                + aster["id"]
                + "/statements/"
                + statement["id"]
                + "/disposition",
                json={
                    "line_reference": "SMOKE-A01-repay",
                    "outcome": "escalated",
                    "trigger": "hardware_damage",
                    "evidence": "Simulated default notice N-17",
                    "rationale": "Default independently confirmed in the simulated notice; retain the disputed repayment line.",
                },
            ).raise_for_status()
        statements = json.load(
            urlopen(api + "/api/v1/deals/" + aster["id"] + "/statements")
        )
        statement = next(doc for doc in statements if doc["id"] == statement["id"])
        exception = next(
            line
            for line in statement["lines"]
            if line["reference"] == "SMOKE-A01-repay"
        )
    recovery_case = exception["disposition"]["case_id"]
    page.get_by_role("button", name="Seal facility record").click()
    download_button = page.get_by_role("button", name="Download facility record").first
    download_button.wait_for()
    with page.expect_download() as export:
        download_button.click()
    exported = Path(export.value.path())
    artifact = json.loads(exported.read_text(encoding="utf-8"))
    disbursement_trust_bundle_path = exported.parent / "browser-disbursement-trust.json"
    disbursement_trust_bytes = (
        json.dumps(disbursement_trust_bundle, sort_keys=True, indent=2) + "\n"
    ).encode()
    disbursement_trust_bundle_path.write_bytes(disbursement_trust_bytes)
    disbursement_trust_bundle_sha256 = hashlib.sha256(disbursement_trust_bytes).hexdigest()
    receipt_artifact_path = exported.parent / "browser-servicing-receipt.txt"
    receipt_artifact_path.write_bytes(
        b"browser synthetic servicing receipt; not settlement evidence\n"
    )
    receipt_digest = hashlib.sha256(receipt_artifact_path.read_bytes()).hexdigest()
    report = subprocess.run(
        [
            sys.executable,
            "-m",
            "packages.reviewer.verify",
            str(exported),
            "--receipt-record",
            f"{receipt_digest}={receipt_artifact_path}",
            "--disbursement-authorization-trust-bundle",
            str(disbursement_trust_bundle_path),
            "--disbursement-authorization-trust-bundle-sha256",
            disbursement_trust_bundle_sha256,
        ],
        stdout=subprocess.PIPE,
        text=True,
        timeout=60,
        check=True,
    )
    offline_report = json.loads(report.stdout)
    assert offline_report["available_cents"] == int(
        final_capacity.replace("$", "").replace(",", "").replace(".", "")
    )
    assert offline_report["draw_disbursement_statement_checks"][0]["source_authorization_status"] == (
        "AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED"
    )
    assert artifact["record"]["underwriting"] and artifact["record"]["collateral"]
    assert any(
        s["name"] == "Servicing statement exceptions" and s["status"] == "BLOCKER"
        for s in artifact["record"]["monitoring"]["signals"]
    )
    page.goto(web + "/recovery/" + recovery_case)
    page.get_by_role("heading", name="Originating statement exception").wait_for()
    page.get_by_text("Facility serials at escalation:", exact=False).wait_for()
    with httpx.Client(base_url=api, timeout=15) as backend:
        recovery_root = "/api/v1/recovery/" + recovery_case
        custodian_headers = {"Authorization": "Bearer browser-one"}
        backend.post(
            recovery_root + "/advance-step",
            headers=custodian_headers,
            json={"expected_step": 0, "evidence": "Browser serial reconciliation"},
        ).raise_for_status()
        backend.post(
            recovery_root + "/approve-escrow", headers=custodian_headers
        ).raise_for_status()
        backend.post(
            recovery_root + "/approve-escrow",
            headers={"Authorization": "Bearer browser-two"},
        ).raise_for_status()
        backend.post(
            recovery_root + "/advance-step",
            headers=custodian_headers,
            json={"expected_step": 1, "evidence": "Backup operator authorization"},
        ).raise_for_status()
        backend.post(
            recovery_root + "/advance-step",
            headers=custodian_headers,
            json={"expected_step": 2, "evidence": "Petition-date appraisal"},
        ).raise_for_status()
        backend.post(
            recovery_root + "/advance-step",
            headers=custodian_headers,
            json={
                "expected_step": 3,
                "evidence": "Buyer screening",
            },
        ).raise_for_status()
    page.reload()
    page.get_by_role("heading", name="Record recovery disposition").wait_for()
    page.get_by_label("Synthetic scenario (default)").uncheck()
    page.get_by_label("Custodian credential or gateway assertion").fill("browser-one")
    page.get_by_label("Disposition reference").fill("BROWSER-RECOVERY-1")
    page.get_by_label("Proceeds USD").fill("1000")
    page.get_by_label("Disposition rationale").fill(
        "Synthetic scenario proceeds applied to the reconciled serial set."
    )
    page.get_by_label("Evidence reference").fill("Browser settlement confirmation")
    page.get_by_role("button", name="Record recovery disposition").click()
    page.reload()
    page.get_by_text("Recorded recovery disposition", exact=True).wait_for()
    page.get_by_text("Facility availability", exact=False).wait_for()
    receipt_bytes = b"browser synthetic recovery receipt; not cash settlement evidence\n"
    receipt_digest = hashlib.sha256(receipt_bytes).hexdigest()
    page.get_by_label("Receipt reference").fill("BROWSER-RECOVERY-RECEIPT-1")
    page.get_by_label("Settlement source identity").fill("SYNTHETIC-TEST-SOURCE")
    page.get_by_label("Settlement source authority").fill("SYNTHETIC-TEST-FIXTURE")
    page.get_by_label("Receipt artifact SHA-256").fill(receipt_digest)
    page.get_by_label("Settled at").fill(
        (datetime.now().astimezone() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
    )
    page.get_by_label("Custodian credential or gateway assertion").fill("browser-two")
    page.get_by_role("button", name="Record independent receipt review").click()
    page.get_by_text("SECOND-PERSON RECEIPT REVIEW RECORDED", exact=False).wait_for()
    page.get_by_text("LEGACY UNSIGNED REVIEW CLAIM", exact=True).wait_for()

    other_deal = next(item for item in deals if item["id"] != aster["id"])
    with httpx.Client(base_url=api, timeout=15) as backend:
        recovery_pool = backend.post(
            "/api/v1/portfolio/abs-pools",
            json={
                "reference": "BROWSER-RECOVERY-RECEIPT-ABS",
                "deal_ids": [aster["id"], other_deal["id"]],
                "super_senior_pct": 25.0,
                "mezzanine_pct": 55.0,
                "equity_pct": 20.0,
                "rvi_floor_pct": 25.0,
                "stress_loss_pct": 80.0,
            },
        )
        recovery_pool.raise_for_status()
    # ABS pooling and remittance collection live on the portfolio Radar screen.
    # Keep the active synthetic facility selected while switching to that
    # operator workflow.
    page.goto(web + "/radar")
    page.get_by_role("heading", name="Multi-facility GPU ABS waterfall").wait_for()
    with page.expect_response(
        lambda response: response.url.endswith("/remittances/collect")
        and response.request.method == "POST"
        and response.status == 201
    ):
        page.get_by_role("button", name="Collect ledger remittance").click()
    with httpx.Client(base_url=api, timeout=15) as backend:
        remittances = backend.get(
            f"/api/v1/portfolio/abs-pools/{recovery_pool.json()['id']}/remittances"
        )
        remittances.raise_for_status()
    recovery_sources = [
        source
        for remittance in remittances.json()
        for source in remittance.get("cash_sources", [])
        if source.get("reference") == "BROWSER-RECOVERY-RECEIPT-1"
    ]
    assert len(recovery_sources) == 1, remittances.json()
    assert recovery_sources[0]["amount_cents"] == 100_000
    assert recovery_sources[0]["evidence_sha256"] == receipt_digest
    assert recovery_sources[0]["receipt_status"] == "REVIEWER_ATTESTATION_RECORDED"
    pool_id = recovery_pool.json()["id"]
    page.goto(web + "/portfolio/abs-pools")
    page.get_by_role("heading", name="ABS pool ledger").wait_for()
    page.get_by_role(
        "link", name="BROWSER-RECOVERY-RECEIPT-ABS", exact=False
    ).click()
    page.get_by_role("heading", name="BROWSER-RECOVERY-RECEIPT-ABS").wait_for()
    page.get_by_role("heading", name="Servicing remittance ledger").wait_for()
    page.get_by_text("REVIEWER_ATTESTATION_RECORDED", exact=False).first.wait_for()
    page.get_by_role("heading", name="Post-collection cash corrections").wait_for()
    with page.expect_response(
        lambda response: response.url.endswith("/remittances/verify")
        and response.request.method == "POST"
        and response.status == 200
    ):
        page.get_by_role("button", name="Verify remittance chain").click()
    page.get_by_text("Chain verified", exact=False).wait_for()
    settlement = page.get_by_role(
        "heading", name="Tranche distribution and receipt review"
    ).first.locator("xpath=..")
    if settlement.get_by_label("Plan reference").count():
        settlement.get_by_label("Plan reference").fill("BROWSER-SYNTHETIC-DISTRIBUTION-1")
        settlement.get_by_role("button", name="Add beneficiary split").first.click()
        first_waterfall = remittances.json()[0]["waterfall"]
        first_component_amount = next(
            first_waterfall[key]
            for key in [
                "servicing_fee_paid_cents",
                "super_senior_interest_paid_cents",
                "mezzanine_interest_paid_cents",
                "super_senior_principal_paid_cents",
                "mezzanine_principal_paid_cents",
                "equity_distribution_paid_cents",
            ]
            if first_waterfall[key] > 0
        )
        split_left = first_component_amount // 2
        split_right = first_component_amount - split_left
        amount_inputs = settlement.get_by_label("Payment amount USD")
        amount_inputs.nth(0).fill(f"{split_left // 100}.{split_left % 100:02d}")
        amount_inputs.nth(1).fill(f"{split_right // 100}.{split_right % 100:02d}")
        for index, beneficiary in enumerate(
            settlement.get_by_label("Beneficiary reference").all(), start=1
        ):
            beneficiary.fill(f"SYNTHETIC-TEST-BENEFICIARY-{index}")
        settlement.get_by_role("button", name="Record distribution plan").click()
    page.reload()
    page.get_by_role(
        "heading", name="Tranche distribution and receipt review"
    ).first.wait_for()
    page.get_by_text("BROWSER-SYNTHETIC-DISTRIBUTION-1", exact=False).wait_for()
    # Use a timestamp after the plan commit but safely behind current wall time;
    # the API correctly rejects both pre-plan and future settlement timestamps.
    page.wait_for_timeout(3000)
    with httpx.Client(base_url=api, timeout=15) as backend:
        plan_response = backend.get(
            f"/api/v1/portfolio/abs-pools/{pool_id}/remittances/1/distribution-plan"
        )
        plan_response.raise_for_status()
        first_payment_reference = plan_response.json()["payments"][0]["payment_reference"]
    payout = b"browser synthetic tranche payout receipt; not settlement evidence\n"
    payout_digest = hashlib.sha256(payout).hexdigest()
    first_payment = settlement.get_by_role(
        "button", name="Record independent receipt review"
    ).first.locator("xpath=ancestor::form")
    assert first_payment.count() == 1, first_payment_reference
    payment_row = first_payment.locator("xpath=ancestor::li")
    assert first_payment_reference in payment_row.inner_text()
    page.evaluate("sessionStorage.setItem('credit.testActor', 'browser-two')")
    first_payment.get_by_label("Receipt reference").fill("BROWSER-SYNTHETIC-PAYOUT-1")
    first_payment.get_by_label("Source identity").fill("SYNTHETIC-TEST-SETTLEMENT-RAIL")
    first_payment.get_by_label("Authority basis").fill("SYNTHETIC-TEST-FIXTURE")
    first_payment.get_by_label("Evidence SHA-256").fill(payout_digest)
    first_payment.get_by_label("Settlement time").fill(
        (datetime.now().astimezone() - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%S")
    )
    with page.expect_response(
        lambda response: response.url.endswith("/verify-receipt")
        and response.request.method == "POST"
    ) as payout_review_response:
        first_payment.get_by_role("button", name="Record independent receipt review").click()
    assert payout_review_response.value.status == 201, payout_review_response.value.text()
    settlement.get_by_text("BROWSER-SYNTHETIC-PAYOUT-1", exact=False).wait_for()
    with httpx.Client(base_url=api, timeout=15) as backend:
        payout_package = backend.get(
            f"/api/v1/portfolio/abs-pools/{pool_id}/remittances/investor-package"
        )
        payout_package.raise_for_status()
        payout_records = payout_package.json()["record"]
        assert payout_records["format"] == "computecredit-abs-trustee/8"
        assert payout_records["distribution_plans"]
        assert payout_records["distribution_receipt_reviews"]
        recorded_plan = payout_records["distribution_plans"][-1]
        first_component = recorded_plan["payments"][0]["component"]
        beneficiary_splits = [
            payment
            for payment in recorded_plan["payments"]
            if payment["component"] == first_component
        ]
        assert len(beneficiary_splits) == 2
        assert sum(item["amount_cents"] for item in beneficiary_splits) == first_component_amount
        reviewed_payment = payout_records["distribution_receipt_reviews"][0]
        assert reviewed_payment["payment_reference"] == beneficiary_splits[0]["payment_reference"]
        assert reviewed_payment["verified_by"] != recorded_plan["recorded_by"]
    statement_csv = "line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
    statement_csv += "".join(
        f"line-{index},{payment['payment_reference']},{payment['beneficiary_reference']},{payment['amount_cents']},{datetime.now(timezone.utc).isoformat()}\n"
        for index, payment in enumerate(recorded_plan["payments"], start=1)
    )
    statement_csv += f"unexpected-line,UNPLANNED-SYNTHETIC-PAYMENT,UNPLANNED-BENEFICIARY,1,{datetime.now(timezone.utc).isoformat()}\n"
    settlement.get_by_label("Statement reference").fill("BROWSER-SYNTHETIC-STATEMENT-1")
    settlement.get_by_label("Source identity").last.fill("SYNTHETIC-TEST-TRUSTEE")
    settlement.get_by_label("Authority basis").last.fill("SYNTHETIC-TEST-FIXTURE")
    settlement.get_by_label("Statement CSV (amounts in integer cents)").fill(statement_csv)
    with page.expect_response(
        lambda response: response.url.endswith("/distribution-statements")
        and response.request.method == "POST"
    ) as statement_response:
        settlement.get_by_role("button", name="Record statement and reconcile").click()
    assert statement_response.value.status == 201, statement_response.value.text()
    settlement.get_by_text(
        "Statement reconciliation recorded. Exceptions remain visible for investigation.",
        exact=True,
    ).wait_for()
    settlement.get_by_label("Combined payout evidence").wait_for()
    assert "statement exceptions" in settlement.get_by_label("Combined payout evidence").inner_text().lower()
    with httpx.Client(base_url=api, timeout=15) as backend:
        distribution_statements = backend.get(
            f"/api/v1/portfolio/abs-pools/{pool_id}/remittances/1/distribution-statements"
        )
        distribution_statements.raise_for_status()
        assert any(
            item["statement_reference"] == "BROWSER-SYNTHETIC-STATEMENT-1"
            for item in distribution_statements.json()
        )
        final_package = backend.get(
            f"/api/v1/portfolio/abs-pools/{pool_id}/remittances/investor-package"
        )
        final_package.raise_for_status()
        assert final_package.json()["record"]["distribution_statements"]
    print(
        "PASS synthetic recovery, ABS collection, payout planning, receipt review, statement reconciliation, and portable package",
        flush=True,
    )
    second = browser.new_context()
    reviewer = second.new_page()
    reviewer.goto(web + "/deals/" + aster["id"] + "/draws")
    with reviewer.expect_download() as independent:
        reviewer.get_by_role("button", name="Download facility record").first.click()
    assert (
        json.loads(Path(independent.value.path()).read_text(encoding="utf-8"))
        == artifact
    )
    second.close()
    print(
        "PASS reconcile statement, confirm recovery trigger, inspect collateral and independently replay sealed facility file",
        flush=True,
    )
    import httpx
    from test_facility import (
        facility as new_facility,
        opening as opening_terms,
        draw as prepare_draw,
    )

    with httpx.Client(base_url=api, timeout=15) as backend:
        base = new_facility(backend)
        backend.post(
            base + "/facility-opening",
            json=dict(opening_terms(), encumbered_racks=["M1"]),
        ).raise_for_status()
        prepare_draw(backend, base, "Mica UI", [("M1", 8000)])
    page.goto(web + "/deals/" + base.split("/")[-1] + "/draws")
    page.get_by_role("button", name="M1", exact=True).wait_for()
    page.get_by_role("button", name="Add evidence").click()
    page.get_by_label("Document type").select_option("borrower_schedule_free")
    for field, value in [
        ("Document title", "Borrower inventory"),
        ("Issuer", "Borrower"),
        ("Issued on", "2020-01-10"),
        ("Reported available to lender on", "2020-01-10"),
        ("Borrower status date", "2020-01-10"),
        ("Source text", "M1 is unencumbered."),
        ("Exact supporting excerpt", "M1 is unencumbered."),
    ]:
        page.get_by_label(field, exact=True).fill(value)
    page.get_by_role("button", name="Save evidence").click()
    page.get_by_text("Evidence saved.", exact=False).wait_for()
    page.get_by_role("button", name="Re-evaluate these racks").click()
    page.get_by_label("Decision date").fill("2020-02-01")
    page.get_by_label("Preparer decision rationale for M1").fill(
        "Borrower inventory conflicts with the opening encumbrance."
    )
    page.get_by_role("button", name="Evaluate and save").click()
    conflict = page.get_by_role("table", name="Source conflicts")
    conflict.locator("summary").filter(has_text="Opening servicing statement").click()
    conflict.locator("summary").filter(has_text="Borrower inventory").click()
    assert (
        "Opening ledger p. 4" in conflict.inner_text()
        and "M1 is unencumbered." in conflict.inner_text()
    )
    page.get_by_text(
        "Policy conditions: Active encumbrance · Insufficient whole-rack capacity"
    ).wait_for()
    print(
        "PASS source attribution for Aster cutoff and Mica ledger conflict", flush=True
    )
    from test_hold_plan import seed_holds
    from datetime import timedelta

    with httpx.Client(base_url=api, timeout=20) as backend:
        base, parent, day = seed_holds(backend)
    page.goto(web + "/deals/" + base.split("/")[-1] + "/draws")
    plan = page.get_by_role("region", name="Hold resolution")
    deadline_value = page.evaluate(
        "() => { const d=new Date(Date.now()+3600000); return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16) }"
    )
    plan.get_by_label("Funding deadline").fill(deadline_value)
    for rack, owner, condition in [
        ("Q-17", "Kai", "Signed extension covering the site forecast"),
        ("Q-29", "Ren", "Secured party release and sufficient availability"),
    ]:
        plan.get_by_label("Owner for " + rack).fill(owner)
        plan.get_by_label("Release condition for " + rack).fill(condition)
    plan.get_by_role("button", name="Save hold plan").click()
    plan.get_by_text("Kai", exact=False).wait_for()
    page.get_by_role("button", name="Q-17", exact=True).click()
    page.get_by_role("button", name="Add evidence").click()
    page.get_by_label("Document type").select_option("signed_extension")
    for label, value in [
        ("Document title", "AM-17"),
        ("Issuer", "Meridian customer"),
        ("Issued on", str(day)),
        ("Reported available to lender on", str(day)),
        ("Amended cutoff", str(day + timedelta(days=8))),
        ("Source text", "Signed amendment extends delivery by eight days."),
        (
            "Exact supporting excerpt",
            "Signed amendment extends delivery by eight days.",
        ),
    ]:
        page.get_by_label(label, exact=True).fill(value)
    page.get_by_role("button", name="Save evidence").click()
    plan.get_by_role(
        "button", name="Review held racks against current evidence"
    ).click()
    page.get_by_role("button", name="Open original hold").wait_for()
    page.get_by_label("Decision rationale").fill(
        "AM-17 covers Q-17. Q-29 remains restricted."
    )
    page.get_by_role("button", name="Record authorization").click()
    page.get_by_label("Servicing action").select_option("book")
    page.get_by_label("Posting amount USD").fill("750000")
    page.get_by_label("Posting reference").fill("BANK-17")
    page.get_by_role("button", name="Post servicing event").click()
    page.get_by_role("listitem").filter(has_text="BANK-17").wait_for()
    plan.get_by_label("Funding deadline").fill(deadline_value)
    plan.get_by_label("Owner for Q-29").fill("Ren")
    plan.get_by_label("Release condition for Q-29").fill(
        "Check release and whole-rack capacity"
    )
    plan.get_by_role("button", name="Save hold plan").click()
    plan.get_by_text("Record a release of an opening encumbrance").click()
    for label, value in [
        ("Release reference", "REL-29"),
        ("Releasing issuer", "Meridian secured party"),
        (
            "Release evidence",
            "Remove Q-29 only from opening statement ML-04; no cash movement.",
        ),
    ]:
        plan.get_by_label(label).fill(value)
    plan.get_by_role("button", name="Record opening release").click()
    plan.get_by_text("Opening release recorded", exact=False).wait_for()
    plan.get_by_role(
        "button", name="Review held racks against current evidence"
    ).click()
    page.get_by_text(
        "Policy conditions: Insufficient whole-rack capacity", exact=True
    ).wait_for()
    page.get_by_label("Decision rationale").fill(
        "REL-29 clears the restriction. The request exceeds capacity by $150,000."
    )
    page.get_by_role("button", name="Record authorization").click()
    page.get_by_role("heading", name="Recorded authorization").wait_for()
    page.get_by_label("Saved review").select_option(parent.split("/")[-1])
    plan.get_by_text("Kai", exact=False).wait_for()
    plan.get_by_role("button", name="Check deadline outcome").click()
    plan.get_by_text(
        "Booked $750,000.00 · Held $400,000.00 · Available $250,000.00", exact=False
    ).wait_for()
    print(
        "PASS assigned holds, signed cure, booked advance, later opening release and linked capacity-only hold",
        flush=True,
    )
    plan.get_by_role("button", name="Inspect Q-17 decision").click()
    page.get_by_label("Servicing action").select_option("repay")
    page.get_by_label("Posting amount USD").fill("90000")
    page.get_by_label("Posting reference").fill("WIRE-42")
    page.get_by_role("button", name="Post servicing event").click()
    page.get_by_role("listitem").filter(has_text="WIRE-42").wait_for()
    page.get_by_text("Import lender statement", exact=True).click()
    facility_statement = page.get_by_role("group").filter(
        has_text="Import lender"
    ).last
    facility_statement.get_by_label("Statement reference", exact=True).fill(
        "Meridian cash confirmation"
    )
    facility_statement.get_by_label("Statement CSV", exact=True).fill(
        "reference,rack,action,amount_cents\nBANK-17,Q-17,book,75000000\nWIRE-42,Q-17,repay,10000000\n"
    )
    page.get_by_role("button", name="Compare statement").click()
    cash = page.get_by_role("table", name="Reconciled statement lines").get_by_role(
        "button", name="WIRE-42"
    )
    cash.click()
    page.get_by_label("Exception disposition").select_option("corrected")
    page.get_by_label("Cash confirmation text").fill(
        "Bank confirms $100,000 settled against WIRE-42."
    )
    page.get_by_label("Supporting evidence reference").fill("Bank confirmation BC-42")
    page.get_by_label("Officer rationale", exact=True).fill(
        "The posting missed $10,000 of settled cash."
    )
    page.get_by_role("button", name="Post corrective repayment").click()
    correction_ledger = page.get_by_label("Repayment ledger correction posting")
    correction_ledger.get_by_text("Available capacity", exact=False).wait_for()
    capacity_text = correction_ledger.inner_text()
    capacity = re.search(
        r"Available capacity\s+\$([\d,]+\.\d{2})\s*→\s*\$([\d,]+\.\d{2})",
        capacity_text,
    )
    assert capacity, f"Correction capacity delta is missing: {capacity_text}"
    before_cents, after_cents = (
        round(float(value.replace(",", "")) * 100) for value in capacity.groups()
    )
    assert after_cents - before_cents == 1_000_000, (
        "Corrective repayment should restore the $10,000 statement variance: "
        f"{capacity.group(0)}"
    )
    page.get_by_text("Correction to WIRE-42", exact=False).wait_for()
    page.get_by_role("button", name="Seal facility record").click()
    with page.expect_download() as cash_file:
        page.get_by_role("button", name="Download facility record").first.click()
    saved_cash_file = Path(cash_file.value.path()).read_bytes()
    file_id = json.loads(saved_cash_file)["id"]
    with urlopen(api + base + "/facility-files/" + file_id) as sealed:
        assert saved_cash_file == sealed.read(), "Browser changed the sealed file bytes"
    cash_result = subprocess.run(
        [sys.executable, "-m", "packages.reviewer.verify", str(cash_file.value.path())],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
        timeout=60,
    )
    assert json.loads(cash_result.stdout)["available_cents"] == 35_000_000
    facility_statement = page.get_by_role("group").filter(
        has_text="Import lender"
    ).last
    facility_statement.get_by_label("Statement reference", exact=True).fill(
        "Meridian after correction"
    )
    facility_statement.get_by_role("button", name="Compare statement").click()
    page.get_by_text("2 matched · 0 exceptions", exact=False).wait_for()
    print(
        "PASS settle repayment variance, inspect capacity, replay receipt and match reimport",
        flush=True,
    )
    with httpx.Client(base_url=api, timeout=20) as backend:
        exercise_blind_draw_replay(
            browser,
            web,
            backend,
            recovery_receipt_bytes=receipt_bytes,
            servicing_receipt_bytes=servicing_receipt_bytes,
        )
        exercise_institutional_workflows(page, web, backend)
    page.goto(web + "/portfolio/abs-pools/" + pool_id)
    # Turn the already allocated servicing receipt into an explicit disputed
    # source event, then collect a new immutable remittance snapshot. The
    # operator UI must see this as a new exception rather than editing the
    # earlier allocation or investor package in place.
    with httpx.Client(base_url=api, timeout=15) as backend:
        dispute = backend.post(
            f"/api/v1/deals/{aster['id']}/servicing/SMOKE-A01-repay/receipt-review-events",
            headers={"Authorization": "Bearer browser-two"},
            json={
                "action": "dispute",
                "reason": "Synthetic browser correction rehearsal; original receipt remains immutable.",
                "disputed_fields": ["source_authority", "settlement"],
            },
        )
        dispute.raise_for_status()
    with page.expect_response(
        lambda response: response.url.endswith("/remittances/collect")
        and response.request.method == "POST"
        and response.status == 201
    ):
        page.get_by_role("button", name="Collect eligible ledger receipts").click()
    with page.expect_response(
        lambda response: response.url.endswith("/remittances/investor-package")
        and response.request.method == "GET"
        and response.status == 200
    ):
        page.get_by_role("button", name="Load sealed exception ledger").click()
    page.get_by_text("Package SHA-256", exact=False).wait_for()
    cash_exception = page.locator("article[aria-label^='Cash exception']").filter(
        has_text="RECEIPT_DISPUTED_AFTER_ALLOCATION"
    ).first
    cash_exception.wait_for()
    exception_evidence = b"synthetic cash exception evidence for browser workflow\n"
    exception_evidence_digest = hashlib.sha256(exception_evidence).hexdigest()
    cash_exception.get_by_label(
        "Evidence file (select retained bytes to verify the digest)"
    ).set_input_files(
        {
            "name": "browser-cash-exception.txt",
            "mimeType": "text/plain",
            "buffer": exception_evidence,
        }
    )
    page.evaluate("sessionStorage.setItem('credit.testActor', 'browser-three')")
    with page.expect_response(
        lambda response: response.url.endswith("/evidence")
        and response.request.method == "POST"
        and response.status == 201
    ):
        cash_exception.get_by_role("button", name="Retain exception evidence").click()
    cash_exception.get_by_text(exception_evidence_digest, exact=False).wait_for()
    page.evaluate("sessionStorage.setItem('credit.testActor', 'browser-four')")
    cash_exception.get_by_label("Decision reference").fill("BROWSER-CASH-EVIDENCE-REVIEW-1")
    cash_exception.get_by_label("Review reason").fill(
        "Synthetic bytes match the selected file for internal workflow rehearsal."
    )
    with page.expect_response(
        lambda response: response.url.endswith("/review")
        and response.request.method == "POST"
        and response.status == 201
    ):
        cash_exception.get_by_role("button", name="Accept bytes for internal review").click()
    page.evaluate("sessionStorage.setItem('credit.testActor', 'browser-five')")
    cash_exception.get_by_label("Finding reference").fill("BROWSER-CASH-FINDING-1")
    cash_exception.get_by_label("Finding note").fill(
        "Seek a future-period correction; preserve the historical allocation."
    )
    with page.expect_response(
        lambda response: "/follow-ups?pool_id=" in response.url
        and response.request.method == "POST"
        and response.status == 201
    ):
        cash_exception.get_by_role("button", name="Record finding: seek correction").click()
    cash_exception.get_by_role("heading", name="Prepare the future-offset proposal").wait_for()
    cash_exception.get_by_label("Correction reason").fill(
        "Synthetic correction proposal for the disputed, previously allocated receipt."
    )
    with page.expect_response(
        lambda response: response.url.endswith("/cash-corrections?pool_id=" + pool_id)
        and response.request.method == "POST"
        and response.status == 201
    ) as correction_response:
        cash_exception.get_by_role("button", name="Record correction proposal").click()
    correction_response.value
    correction_card = page.locator("article").filter(
        has=page.get_by_role("heading", name="Independent correction decision")
    ).last
    correction_card.wait_for()
    authority_bytes = b"synthetic transaction authority document; no legal effect asserted\n"
    authority_digest = hashlib.sha256(authority_bytes).hexdigest()
    correction_card.get_by_label("Authority document").set_input_files(
        {
            "name": "browser-correction-authority.txt",
            "mimeType": "text/plain",
            "buffer": authority_bytes,
        }
    )
    page.evaluate("sessionStorage.setItem('credit.testActor', 'browser-six')")
    with page.expect_response(
        lambda response: response.url.endswith("/authority-evidence?pool_id=" + pool_id)
        and response.request.method == "POST"
        and response.status == 201
    ):
        correction_card.get_by_role("button", name="Retain authority document").click()
    correction_card.get_by_text(authority_digest, exact=False).wait_for()
    page.evaluate("sessionStorage.setItem('credit.testActor', 'browser-seven')")
    correction_card.locator("select").nth(0).select_option("approve_future_offset")
    correction_card.locator("select").nth(1).select_option("permitted_for_future_offset")
    correction_card.get_by_label("Authority reference").fill("BROWSER-SYNTHETIC-AUTHORITY-1")
    correction_card.get_by_label("Decision reference").fill("BROWSER-CASH-APPROVAL-1")
    correction_card.get_by_label("Reviewer reason").fill(
        "Synthetic internal future-offset rehearsal; legal effect remains unverified."
    )
    with page.expect_response(
        lambda response: response.url.endswith("/review?pool_id=" + pool_id)
        and response.request.method == "POST"
        and response.status == 201
    ):
        correction_card.get_by_role("button", name="Record independent review").click()
    page.get_by_text("APPROVED AWAITING FUTURE CASH", exact=False).wait_for()
    approved_correction = page.locator("article").filter(
        has_text="APPROVED AWAITING FUTURE CASH"
    ).last
    approved_correction.get_by_text("$400,000.00 proposal", exact=False).wait_for()
    assert "$400,000.00 outstanding" in approved_correction.inner_text()
    with httpx.Client(base_url=api, timeout=15) as backend:
        approved_rows = backend.get(
            f"/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-corrections",
            params={"pool_id": pool_id},
        )
        approved_rows.raise_for_status()
        matched = [row for row in approved_rows.json() if row["application_status"] == "APPROVED_AWAITING_FUTURE_CASH"]
        assert len(matched) == 1 and matched[0]["amount_cents"] == 40_000_000
        assert matched[0]["applied_cents"] == 0 and matched[0]["outstanding_cents"] == 40_000_000
    print(
        "PASS multi-actor correction evidence, proposal, authority review and outstanding balance",
        flush=True,
    )
    rental_response = page.goto(
        web + "/oracle/rentals", wait_until="domcontentloaded", timeout=60000
    )
    assert rental_response and rental_response.status == 200, "/oracle/rentals"
    for heading in [
        "Permissioned rental observations",
        "Evidence status",
        "1 · Record source evidence",
        "2 · Review one observation",
        "3 · Publish a closed window",
        "Independent offline replay",
    ]:
        page.get_by_role("heading", name=heading, exact=True).wait_for(timeout=30000)
    page.get_by_label("Grantor-signed permission claim JSON").wait_for()
    for button_name in [
        "Record observed source",
        "Load private review packet",
        "Verify and publish rental print",
        "Download signed index",
        "Download private witness",
    ]:
        page.get_by_role("button", name=button_name, exact=True).wait_for()
    print("PASS /oracle/rentals workbench headings and controls", flush=True)

    custody_response = page.goto(
        web + "/security/custody-bundle-reviews",
        wait_until="domcontentloaded",
        timeout=60000,
    )
    assert (
        custody_response and custody_response.status == 200
    ), "/security/custody-bundle-reviews"
    for heading in [
        "Custody bundle review",
        "Verify and register an offline review",
    ]:
        page.get_by_role("heading", name=heading, exact=True).wait_for(timeout=30000)
    for label in [
        "Sealed custody bundle (.zip)",
        "Offline replay report (.json)",
        "Signed reviewer attestation (.json)",
        "Pinned reviewer trust bundle (.json)",
        "Independently obtained reviewer trust SHA-256 pin",
    ]:
        page.get_by_label(label).wait_for()
    page.get_by_role(
        "button", name="Verify signature and register", exact=True
    ).wait_for()
    print(
        "PASS /security/custody-bundle-reviews headings and controls", flush=True
    )

    oracle_response = page.goto(
        web + "/oracle", wait_until="domcontentloaded", timeout=60000
    )
    assert oracle_response and oracle_response.status == 200, "/oracle"
    page.get_by_role("heading", name="Permission history", exact=True).wait_for(
        timeout=30000
    )
    permission_input = page.get_by_label("Permission SHA-256")
    permission_input.wait_for()
    inspect_history_button = page.get_by_role(
        "button", name="Inspect history", exact=True
    )
    inspect_history_button.wait_for()
    permission_input.fill("not-a-valid-sha256")
    inspect_history_button.click()
    page.get_by_role("alert").filter(
        has_text="Enter a 64-character lowercase SHA-256 digest."
    ).wait_for()
    print("PASS /oracle permission history input validation", flush=True)

    verify_response = page.goto(
        web + "/security/verify", wait_until="domcontentloaded", timeout=60000
    )
    assert verify_response and verify_response.status == 200, "/security/verify"
    page.get_by_role(
        "heading", name="Offline cryptographic verifier"
    ).wait_for(state="visible", timeout=30000)
    page.get_by_text("Zero bytes uploaded").first.wait_for(
        state="visible", timeout=30000
    )
    page.locator('input[type="file"]').first.wait_for(
        state="visible", timeout=30000
    )
    # Exercise browser-local Institutional Handoff Manifest verification with a live signed tabletop packet
    rehearsal_resp = httpx.post(
        f"{api}/api/v1/tabletop/rehearse",
        json={"scenario_id": "colo_step_in_tabletop", "params": {}},
        timeout=30.0,
    )
    assert rehearsal_resp.status_code == 200, rehearsal_resp.text
    signed_rehearsal = rehearsal_resp.json()
    rehearsal_bytes = (json.dumps(signed_rehearsal, indent=2) + "\n").encode("utf-8")
    rehearsal_name = f"colo_step_in_tabletop-{signed_rehearsal['artifact_sha256'][:12]}.json"
    handoff_manifest = {
        "format": "computecredit-institutional-handoff-manifest/1",
        "handoff_id": "smoke-handoff-01",
        "institution_ref": "synthetic-smoke-lender",
        "wave2_tabletop_replays": [
            {"path": rehearsal_name, "sha256": hashlib.sha256(rehearsal_bytes).hexdigest()}
        ],
    }
    manifest_bytes = (json.dumps(handoff_manifest, indent=2) + "\n").encode("utf-8")
    page.locator('input[type="file"]').first.set_input_files(
        [
            {"name": rehearsal_name, "mimeType": "application/json", "buffer": rehearsal_bytes},
            {"name": "handoff-manifest.json", "mimeType": "application/json", "buffer": manifest_bytes},
        ]
    )
    page.get_by_text("HANDOFF VERIFIED LOCAL").first.wait_for(
        state="visible", timeout=15000
    )
    print("PASS /security/verify (including browser-local handoff manifest)", flush=True)

    boards_response = page.goto(
        web + "/boards", wait_until="domcontentloaded", timeout=60000
    )
    assert boards_response and boards_response.status == 200, "/boards"
    page.get_by_role(
        "heading", name="Institutional credit boards"
    ).wait_for(state="visible", timeout=30000)
    page.get_by_text("Evidence-continuity lifecycle flow").first.wait_for(
        state="visible", timeout=30000
    )
    page.get_by_text("Signal Desk evidence claim grammar").first.wait_for(
        state="visible", timeout=30000
    )
    print("PASS /boards", flush=True)

    atlas_response = page.goto(
        web + "/atlas", wait_until="domcontentloaded", timeout=60000
    )
    assert atlas_response and atlas_response.status == 200, "/atlas"
    page.get_by_text("CCOS-000 FLOOR").first.wait_for(
        state="visible", timeout=30000
    )
    page.get_by_role("button", name="Depth · 12 Why-Ladders & Labs").click()
    page.get_by_role("tab", name="Layer 2 · Analogy & Transfer Puzzle").click()
    page.get_by_text("Where the analogy breaks").first.wait_for(
        state="visible", timeout=15000
    )
    page.get_by_role(
        "tab", name="Layer 3 · Formal Terms, Provenance & Lab Proof"
    ).click()
    page.get_by_text("Pinned source provenance").first.wait_for(
        state="visible", timeout=15000
    )
    print("PASS /atlas Breadth & Depth Field Atlas Studio", flush=True)

    tabletop_response = page.goto(
        web + "/tabletop", wait_until="domcontentloaded", timeout=60000
    )
    assert tabletop_response and tabletop_response.status == 200, "/tabletop"
    page.get_by_role(
        "heading", name="Institutional Tabletop & Replay Studio"
    ).wait_for(state="visible", timeout=30000)
    page.get_by_role("button", name="Run Sealed Rehearsal").click()
    page.get_by_text("Artifact SHA-256:").first.wait_for(
        state="visible", timeout=15000
    )
    page.get_by_role("button", name="Verify Offline in Browser (WebCrypto)").click()
    page.get_by_text("Browser-local SHA-256 & Ed25519 signature matched").first.wait_for(
        state="visible", timeout=15000
    )
    print("PASS /tabletop integer-cent sealed rehearsal + WebCrypto Ed25519 verify", flush=True)

    palette_button = page.get_by_role("button", name="Command palette")
    if palette_button.count() > 0:
        palette_button.first.click()
    else:
        page.keyboard.press("Control+k")
    palette_dialog = page.get_by_role("dialog", name="Command palette")
    palette_dialog.wait_for(state="visible", timeout=15000)
    palette_dialog.locator("input").first.fill("Offline verifier")
    palette_dialog.get_by_text("Offline verifier").first.wait_for(
        state="visible", timeout=15000
    )
    page.keyboard.press("Escape")
    palette_dialog.wait_for(state="hidden", timeout=15000)
    print("PASS command-palette", flush=True)

    assert not errors, errors
    print(
        "PASS: no browser console errors, page errors or HTTP 5xx responses", flush=True
    )
    browser.close()
