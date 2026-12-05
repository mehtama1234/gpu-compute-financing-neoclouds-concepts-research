"""Track 1 tests: Multi-Party Co-Signing Ceremony (4-Eyes Credit Committee + Independent Trustee Quorum)."""

from copy import deepcopy
import pytest

from packages.reviewer.verify import verify
from packages.reviewer.verify_abs import verify_abs_package
from test_facility import facility, reserved_draw


def test_public_keys_returns_three_distinct_role_keys(client):
    resp = client.get("/api/v1/attestations/public-keys")
    assert resp.status_code == 200
    keys = resp.json()["keys"]
    assert len(keys) == 3

    roles = [k["role"] for k in keys]
    assert roles == ["credit_officer", "collateral_agent", "trustee"]
    assert all(k["algorithm"] == "Ed25519" for k in keys)
    assert len({k["key_id"] for k in keys}) == 3
    assert len({k["public_key_hex"] for k in keys}) == 3


def test_facility_file_cosigning_quorum_and_offline_tamper_rejection(client):
    keys = client.get("/api/v1/attestations/public-keys").json()["keys"]
    trusted = {k["public_key_hex"] for k in keys}

    # 1. Seal a facility file -> starts PENDING_COSIGN with 1 credit_officer attestation
    base, _, _, _ = reserved_draw(client)
    seal_resp = client.post(base + "/facility-files", json={})
    assert seal_resp.status_code == 201, seal_resp.text
    sealed = seal_resp.json()
    assert sealed["quorum_status"] == "PENDING_COSIGN"
    assert len(sealed["attestations"]) == 1
    assert sealed["attestations"][0]["signer_role"] == "credit_officer"

    fid = sealed["id"]
    metadata = client.get(base + "/facility-files").json()
    assert [(f["id"], f["quorum_status"]) for f in metadata] == [(fid, "PENDING_COSIGN")]
    pending_packet = client.get(f"{base}/facility-files/{fid}").json()
    assert pending_packet["quorum_status"] == "PENDING_COSIGN"

    # Single-signature packet passes non-quorum verification, but MUST fail require_quorum=True
    non_quorum = verify(pending_packet, trusted_pubkeys=trusted)
    assert non_quorum["quorum_status"] == "PENDING_COSIGN"
    with pytest.raises(ValueError, match="Quorum not met"):
        verify(pending_packet, trusted_pubkeys=trusted, require_quorum=True)

    # Forgery test A: claiming ATTESTED_FINAL with only 1 signature MUST be rejected offline
    fake_final = deepcopy(pending_packet)
    fake_final["quorum_status"] = "ATTESTED_FINAL"
    with pytest.raises(ValueError, match="Quorum not met"):
        verify(fake_final, trusted_pubkeys=trusted)

    # Forgery test B: duplicating the same role signature MUST be rejected offline
    dup_role = deepcopy(pending_packet)
    dup_role["attestations"].append(deepcopy(dup_role["attestations"][0]))
    dup_role["quorum_status"] = "ATTESTED_FINAL"
    with pytest.raises(ValueError, match="Duplicate signer role"):
        verify(dup_role, trusted_pubkeys=trusted)

    # 2. Co-sign by collateral_agent -> transitions to ATTESTED_FINAL
    cosign_resp = client.post(
        f"{base}/facility-files/{fid}/cosign",
        json={"role": "collateral_agent", "note": "4-eyes collateral verification complete"},
    )
    assert cosign_resp.status_code == 200, cosign_resp.text
    cosigned = cosign_resp.json()
    assert cosigned["quorum_status"] == "ATTESTED_FINAL"
    assert len(cosigned["attestations"]) == 2
    assert {a["signer_role"] for a in cosigned["attestations"]} == {
        "credit_officer",
        "collateral_agent",
    }
    assert cosigned["attestations"][1]["note"] == "4-eyes collateral verification complete"
    assert "signed_at" in cosigned["attestations"][1]

    # 3. Duplicate role co-sign MUST return HTTP 409
    dup_resp = client.post(
        f"{base}/facility-files/{fid}/cosign",
        json={"role": "collateral_agent"},
    )
    assert dup_resp.status_code == 409

    # 4. Re-download finalized packet and verify offline with require_quorum=True
    metadata = client.get(base + "/facility-files").json()
    assert [(f["id"], f["quorum_status"]) for f in metadata] == [(fid, "ATTESTED_FINAL")]
    final_packet = client.get(f"{base}/facility-files/{fid}").json()
    assert final_packet["quorum_status"] == "ATTESTED_FINAL"
    verified = verify(
        final_packet,
        trusted_pubkeys=trusted,
        require_quorum=True,
        required_roles={"credit_officer", "collateral_agent"},
    )
    assert verified["quorum"]["verified"] is True
    assert verified["quorum"]["quorum_met"] is True
    assert verified["quorum"]["signer_count"] == 2
    assert verified["quorum"]["roles"] == ["collateral_agent", "credit_officer"]

    # Missing required role fails
    with pytest.raises(ValueError, match="missing required role"):
        verify(
            final_packet,
            trusted_pubkeys=trusted,
            require_quorum=True,
            required_roles={"credit_officer", "trustee"},
        )

    # 5. Tampering with the co-signature bytes MUST be rejected offline
    tampered = deepcopy(final_packet)
    sig = tampered["attestations"][1]["signature_hex"]
    flipped = ("0" if sig[0] != "0" else "1") + sig[1:]
    tampered["attestations"][1]["signature_hex"] = flipped
    with pytest.raises(ValueError, match="Invalid Ed25519 attestation signature"):
        verify(tampered, trusted_pubkeys=trusted)


def test_abs_investor_package_cosigning_quorum(client):
    keys = client.get("/api/v1/attestations/public-keys").json()["keys"]
    trusted = {k["public_key_hex"] for k in keys}

    b1 = facility(client)
    b2 = facility(client)
    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="ComputeCredit-ABS-Quorum-2026",
            deal_ids=[b1.split("/")[-1], b2.split("/")[-1]],
            super_senior_pct=25.0,
            mezzanine_pct=55.0,
            equity_pct=20.0,
            rvi_floor_pct=25.0,
            stress_loss_pct=80.0,
        ),
    ).json()
    remit_base = f"/api/v1/portfolio/abs-pools/{pool['id']}/remittances"

    # 1. Initial investor package starts PENDING_COSIGN with trustee attestation only
    pkg_pending = client.get(remit_base + "/investor-package").json()
    assert pkg_pending["quorum_status"] == "PENDING_COSIGN"
    assert len(pkg_pending["attestations"]) == 1
    assert pkg_pending["attestations"][0]["signer_role"] == "trustee"

    with pytest.raises(ValueError, match="Quorum not met"):
        verify_abs_package(pkg_pending, trusted_pubkeys=trusted, require_quorum=True)

    # 2. Mismatched expected_sha256 MUST return HTTP 409
    bad_digest = "0" * 64
    mismatch = client.post(
        remit_base + "/investor-package/cosign",
        json={"role": "collateral_agent", "expected_sha256": bad_digest},
    )
    assert mismatch.status_code == 409

    # 3. Co-sign with matching digest by collateral_agent -> transitions to ATTESTED_FINAL
    cosign_resp = client.post(
        remit_base + "/investor-package/cosign",
        json={
            "role": "collateral_agent",
            "expected_sha256": pkg_pending["sha256"],
            "note": "Independent collateral agent verified ABS remittance waterfall",
        },
    )
    assert cosign_resp.status_code == 200, cosign_resp.text
    cosign_body = cosign_resp.json()
    assert cosign_body["pool_id"] == pool["id"]
    assert cosign_body["sha256"] == pkg_pending["sha256"]
    assert cosign_body["quorum_status"] == "ATTESTED_FINAL"
    assert len(cosign_body["attestations"]) == 2

    # 4. Duplicate role co-sign MUST return HTTP 409
    dup = client.post(
        remit_base + "/investor-package/cosign",
        json={"role": "collateral_agent", "expected_sha256": pkg_pending["sha256"]},
    )
    assert dup.status_code == 409

    # 5. Subsequent GET /investor-package returns ATTESTED_FINAL and passes offline quorum check
    pkg_final = client.get(remit_base + "/investor-package").json()
    assert pkg_final["sha256"] == pkg_pending["sha256"]
    assert pkg_final["quorum_status"] == "ATTESTED_FINAL"
    assert len(pkg_final["attestations"]) == 2

    summary = verify_abs_package(
        pkg_final,
        trusted_pubkeys=trusted,
        require_quorum=True,
        required_roles={"trustee", "collateral_agent"},
    )
    assert summary["verified"] is True
    assert summary["quorum"]["verified"] is True
    assert summary["quorum"]["quorum_met"] is True
    assert summary["quorum"]["roles"] == ["collateral_agent", "trustee"]
