"""Deterministic integer-cent and SHA-256 sealing tests for Wave 2 Institutional Tabletop Studio."""
from __future__ import annotations

from copy import deepcopy
import pytest
from fastapi.testclient import TestClient

from apps.api.main import app
from packages.quant_kernel.wave2_tabletop import (
    PRESETS,
    run_tabletop_rehearsal,
    verify_tabletop_rehearsal,
)


def test_all_four_wave2_tabletop_scenarios_conserve_cents_and_seal_deterministically():
    for scenario_id in PRESETS:
        a = run_tabletop_rehearsal(scenario_id)
        b = run_tabletop_rehearsal(scenario_id)
        assert a == b
        assert a["format"] == "computecredit-tabletop-rehearsal/1"
        assert a["evidence_class"] == "SYNTHETIC_TABLETOP_REHEARSAL"
        assert a["institutional_gate_status"] == "OPEN_AWAITING_AUTHORIZED_EVIDENCE"
        assert a["outcomes"]["conservation_check_passed"] is True
        assert len(a["artifact_sha256"]) == 64

        verified = verify_tabletop_rehearsal(a)
        assert verified["scenario_id"] == scenario_id
        assert verified["artifact_sha256"] == a["artifact_sha256"]
        assert verified["conservation_check_passed"] is True
        assert verified["institutional_acceptance"] is False

    # Verify exact Wave 2 default benchmarks
    step_in = run_tabletop_rehearsal("colo_step_in_tabletop")
    assert step_in["outcomes"]["step_in_net_recovery_cents"] == 8_950_000_000
    assert step_in["outcomes"]["forced_liq_net_recovery_cents"] == 4_500_000_000
    assert step_in["outcomes"]["recovery_advantage_cents"] == 4_450_000_000

    synd = run_tabletop_rehearsal("syndicate_waiver_rehearsal")
    assert synd["outcomes"]["majority_waiver_passes_over_objection"] is True
    assert synd["outcomes"]["sub_participant_direct_vote_bps"] == 0
    assert synd["outcomes"]["sub_participant_extra_loss_cents"] == 2_775_000_000


def test_verify_tabletop_rehearsal_fails_closed_on_tampering():
    valid = run_tabletop_rehearsal("colo_step_in_tabletop")

    tampered_cent = deepcopy(valid)
    tampered_cent["outcomes"]["step_in_net_recovery_cents"] += 1
    with pytest.raises(ValueError, match="artifact_sha256 mismatch"):
        verify_tabletop_rehearsal(tampered_cent)

    tampered_gate = deepcopy(valid)
    tampered_gate["institutional_gate_status"] = "CLOSED"
    with pytest.raises(ValueError, match="Unexpected institutional_gate_status"):
        verify_tabletop_rehearsal(tampered_gate)


def test_tabletop_api_presets_and_rehearse_endpoints():
    with TestClient(app) as client:
        r_presets = client.get("/api/v1/tabletop/presets")
        assert r_presets.status_code == 200
        body = r_presets.json()
        assert body["evidence_class"] == "SYNTHETIC_TABLETOP_REHEARSAL"
        assert len(body["presets"]) == 4

        r_run = client.post(
            "/api/v1/tabletop/rehearse",
            json={
                "scenario_id": "ddtl_serial_gate_rehearsal",
                "params": {"facility_cents": 72_500_000_000, "idle_days": 90},
            },
        )
        assert r_run.status_code == 200
        rehearsal = r_run.json()
        assert rehearsal["outcomes"]["stranded_debt_lta_gated_cents"] == 0
        assert rehearsal["outcomes"]["conservation_check_passed"] is True
        assert len(rehearsal["artifact_sha256"]) == 64
        assert rehearsal["attestation"]["algorithm"] == "Ed25519"
        assert rehearsal["attestation"]["signer_role"] == "credit_officer"

        from apps.api.security.attestation import ROLES, public_key_info
        from packages.reviewer.signing_trust import create_bundle

        trust_bundle = create_bundle({"keys": [public_key_info(r) for r in ROLES]})
        verified = verify_tabletop_rehearsal(rehearsal, trust_bundle=trust_bundle)
        assert verified["artifact_sha256"] == rehearsal["artifact_sha256"]
        assert verified["attestation_verified"] is True
        assert verified["signer_role"] == "credit_officer"
        assert verified["trust_status"] == "TRUSTED_ACTIVE_KEY"
        assert verified["institutional_acceptance"] is False

        # Flip signature bit -> must fail closed
        bad_sig = deepcopy(rehearsal)
        sig_hex = bad_sig["attestation"]["signature_hex"]
        bad_sig["attestation"]["signature_hex"] = ("0" if sig_hex[0] != "0" else "1") + sig_hex[1:]
        with pytest.raises(Exception):
            verify_tabletop_rehearsal(bad_sig, trust_bundle=trust_bundle)

        # Revoke credit_officer key in trust bundle -> must fail closed
        revoked_bundle = deepcopy(trust_bundle)
        for entry in revoked_bundle["keys"]:
            if entry["role"] == "credit_officer":
                entry["status"] = "revoked"
        with pytest.raises(ValueError, match="revoked|active"):
            verify_tabletop_rehearsal(rehearsal, trust_bundle=revoked_bundle)
