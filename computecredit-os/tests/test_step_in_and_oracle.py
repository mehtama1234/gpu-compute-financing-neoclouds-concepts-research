"""End-to-end tests for 72-Hour Step-In Readiness, Wrong-Way-Risk Policy Binding & Signed Oracle Bundles."""

from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import asyncio
import json
import pytest

from apps.api.draws import canonical
from apps.api.security.attestation import sign_digest, verify_attestation
from packages.reviewer.verify_oracle import verify_oracle_bundle


def _create_deal(client, name: str) -> str:
    res = client.post(
        "/api/v1/deals",
        json=dict(
            name=name,
            principal=40_000_000.0,
            annual_revenue=22_000_000.0,
            tenor_months=36,
            rate=0.11,
        ),
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_step_in_readiness_gates_wrong_way_risk_and_backup_operator_sla(client):
    deal_id = _create_deal(client, "Zeta Step-In Readiness Cluster")
    base = f"/api/v1/deals/{deal_id}/step-in"

    # 1. Fresh deal starts HOLD / not ABS-eligible with 0/5 rails
    r0 = client.get(f"{base}/readiness")
    assert r0.status_code == 200, r0.text
    b0 = r0.json()
    assert b0["closing_gate"] == "HOLD"
    assert b0["abs_eligible"] is False
    assert b0["ready_rails"] == 0
    assert b0["total_rails"] == 5

    # 2. Backup operator >72h or without BIS/NIST clearance is rejected (422)
    bad_hours = client.post(
        f"{base}/backup-operator",
        json=dict(
            operator_name="SlowOps LLC",
            takeover_window_hours=96,
            sla_days=30,
            monthly_standby_fee_cents=2_500_000,
            bis_nist_cleared=True,
            evidence_reference="SLA-001",
        ),
    )
    assert bad_hours.status_code == 422

    bad_bis = client.post(
        f"{base}/backup-operator",
        json=dict(
            operator_name="UnclearOps LLC",
            takeover_window_hours=48,
            sla_days=30,
            monthly_standby_fee_cents=2_500_000,
            bis_nist_cleared=False,
            evidence_reference="SLA-002",
        ),
    )
    assert bad_bis.status_code == 422

    # 3. Compliant 48h / 30-day BIS/NIST-cleared backup operator succeeds
    ok_op = client.post(
        f"{base}/backup-operator",
        json=dict(
            operator_name="Apex Cluster Ops",
            takeover_window_hours=48,
            sla_days=45,
            monthly_standby_fee_cents=3_500_000,
            bis_nist_cleared=True,
            evidence_reference="SLA-APEX-2026",
        ),
    )
    assert ok_op.status_code == 201, ok_op.text

    # 4. Wrong-way-risk RVI (vendor_affiliated=True) MUST be rejected with 422
    captive_rvi = client.post(
        f"{base}/bind-policy",
        json=dict(
            product="RVI",
            insurer_name="OEM Captive Re",
            insurer_rating="A",
            vendor_affiliated=True,
            attachment_cents=0,
            limit_cents=1_500_000_000,
            insured_value_cents=4_000_000_000,
            annual_premium_bps=185,
            tria_included=True,
            policy_reference="RVI-CAPTIVE-1",
        ),
    )
    assert captive_rvi.status_code == 422
    assert "Wrong-way risk" in captive_rvi.text

    # 5. Under-insured EDP (<80% coinsurance) MUST be rejected with 422
    under_edp = client.post(
        f"{base}/bind-policy",
        json=dict(
            product="EDP",
            insurer_name="Global Specialty Ins",
            insurer_rating="AA-",
            vendor_affiliated=False,
            attachment_cents=0,
            limit_cents=2_000_000_000,  # 50% < 80%
            insured_value_cents=4_000_000_000,
            annual_premium_bps=120,
            tria_included=True,
            policy_reference="EDP-LOW-1",
        ),
    )
    assert under_edp.status_code == 422

    # 6. Binding non-captive A-rated RVI succeeds and returns Ed25519-signed certificate
    rvi = client.post(
        f"{base}/bind-policy",
        json=dict(
            product="RVI",
            insurer_name="Zurich Specialty RVI",
            insurer_rating="AA-",
            vendor_affiliated=False,
            attachment_cents=0,
            limit_cents=1_500_000_000,
            insured_value_cents=4_000_000_000,
            annual_premium_bps=185,
            tria_included=True,
            policy_reference="RVI-ZURICH-2026",
        ),
    )
    assert rvi.status_code == 201, rvi.text
    cert = rvi.json()
    assert cert["annual_premium_cents"] == 27_750_000
    keys = client.get("/api/v1/attestations/public-keys").json()["keys"]
    trusted = {k["public_key_hex"] for k in keys}
    verified_cert = verify_attestation(
        cert["sha256"], cert["attestation"], trusted_pubkeys=trusted
    )
    assert verified_cert["verified"] is True
    assert verified_cert["signer_role"] == "collateral_agent"

    # 7. Readiness now has 2/5 rails READY (backup_operator_sla + risk_transfer_coverage)
    r1 = client.get(f"{base}/readiness").json()
    assert r1["ready_rails"] == 2
    assert r1["readiness_score_pct"] == 40.0
    assert r1["closing_gate"] == "HOLD"


def test_signed_oracle_index_bundle_offline_verification_and_tamper_rejection(client):
    # Publish a valid 10-participant, 10%-capped, 2-day locked print for SKU "B200-SIGNED"
    day = date.today() - timedelta(days=5)
    trades = [
        dict(
            reference=f"TR-SIG-{i}",
            participant=f"neocloud-{i}",
            day=(day - timedelta(days=i % 2)).isoformat(),
            price="4.20",
            volume="12",
            arm_length=True,
            family="rental_dscr",
            sku="B200-SIGNED",
        )
        for i in range(10)
    ]
    tick_res = client.post(
        "/api/v1/oracle/ticks",
        json=dict(
            family="rental_dscr",
            sku="B200-SIGNED",
            day=day.isoformat(),
            trades=trades,
            synthetic=True,
        ),
    )
    assert tick_res.status_code == 201, tick_res.text

    # Export signed bundle and verify offline against trusted public keys
    keys = client.get("/api/v1/attestations/public-keys").json()["keys"]
    trusted = {k["public_key_hex"] for k in keys}
    bundle = client.get("/api/v1/oracle/indices/rental_dscr/B200-SIGNED/signed-bundle").json()

    verified = verify_oracle_bundle(bundle, trusted_pubkeys=trusted)
    assert verified["family"] == "rental_dscr"
    assert verified["sku"] == "B200-SIGNED"
    assert verified["tick_count"] == 1
    assert verified["data_status"] == "SYNTHETIC_SCENARIO"
    assert verified["attestation"]["verified"] is True
    assert verified["attestation"]["signer_role"] == "trustee"

    legacy = deepcopy(bundle)
    legacy["record"]["ticks"][0].pop("synthetic")
    legacy["sha256"] = sha256(canonical(legacy["record"])).hexdigest()
    legacy["attestation"] = asyncio.run(sign_digest(legacy["sha256"], "trustee"))
    assert verify_oracle_bundle(legacy, trusted_pubkeys=trusted)["data_status"] == (
        "UNCLASSIFIED_LEGACY_DATA"
    )

    mislabeled = deepcopy(bundle)
    mislabeled["record"]["ticks"][0]["synthetic"] = False
    mislabeled["sha256"] = sha256(canonical(mislabeled["record"])).hexdigest()
    mislabeled["attestation"] = asyncio.run(sign_digest(mislabeled["sha256"], "trustee"))
    with pytest.raises(ValueError, match="without reviewed source observations"):
        verify_oracle_bundle(mislabeled, trusted_pubkeys=trusted)

    # Tamper test: mutating index value + recomputing sha256 MUST be rejected by Ed25519!
    forged = deepcopy(bundle)
    forged["record"]["ticks"][0]["value"] = 9.99
    forged["sha256"] = sha256(canonical(forged["record"])).hexdigest()
    with pytest.raises(ValueError, match="mismatch|Invalid Ed25519"):
        verify_oracle_bundle(forged, trusted_pubkeys=trusted)

    for field, invalid_value in (
        ("value", float("nan")),
        ("volume", float("inf")),
        ("participants", "10"),
        ("max_share_pct", -0.1),
    ):
        malformed = deepcopy(bundle)
        malformed["record"]["ticks"][0][field] = invalid_value
        malformed["sha256"] = sha256(canonical(malformed["record"])).hexdigest()
        malformed["attestation"] = asyncio.run(
            sign_digest(malformed["sha256"], "trustee")
        )
        with pytest.raises(
            ValueError,
            match="invalid value, volume, participant count, or contributor share",
        ):
            verify_oracle_bundle(malformed, trusted_pubkeys=trusted)
