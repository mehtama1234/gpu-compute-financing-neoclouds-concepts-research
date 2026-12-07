from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from packages.oracle.permission import canonical_permission_bytes
from packages.oracle.permission_revocation import (
    FORMAT as REVOCATION_FORMAT,
    canonical_revocation_bytes,
)
from packages.reviewer.rental_dossier_link import (
    FORMAT,
    SCOPE,
    verify_rental_oracle_dossier_entry,
)
from packages.reviewer.signing_trust import create_bundle


def _build_settled_rental_dossier(client, monkeypatch, tmp_path, *, tag: str):
    grantor_private = Ed25519PrivateKey.from_private_bytes(b"\x73" * 32)
    grantor_public = grantor_private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    grantor_key_id = sha256(grantor_public).hexdigest()[:16]
    permission_bundle = {
        "format": "computecredit-oracle-permission-trust/1",
        "keys": [{
            "key_id": grantor_key_id,
            "grantor_reference": f"dossier-rental-grantor-{tag}",
            "public_key_hex": grantor_public.hex(),
            "status": "active",
        }],
    }
    permission_bundle_path = tmp_path / "permission-trust.json"
    permission_bundle_raw = json.dumps(
        permission_bundle, sort_keys=True, separators=(",", ":")
    ).encode()
    permission_bundle_path.write_bytes(permission_bundle_raw)
    permission_bundle_digest = sha256(permission_bundle_raw).hexdigest()
    monkeypatch.setenv("ORACLE_PERMISSION_TRUST_BUNDLE_PATH", str(permission_bundle_path))
    monkeypatch.setenv("ORACLE_PERMISSION_TRUST_BUNDLE_SHA256", permission_bundle_digest)
    monkeypatch.setenv("CUSTODIANS", json.dumps({
        "reviewer-one": "token-one",
        "reviewer-two": "token-two",
    }))

    archive_dir = tmp_path / f"dossier-archive-{tag}"
    (archive_dir / "evidence").mkdir(parents=True)
    (archive_dir / "permissions").mkdir(parents=True)
    (archive_dir / "revocations").mkdir(parents=True)

    today = datetime.now(timezone.utc).date()
    settlement_day = today - timedelta(days=1)
    sku = f"TEST-H200-DOSSIER-{tag.upper()}"
    observation_ids = []
    evidence_files = {}
    permission_files = {}
    first_permission_digest = None

    for index in range(10):
        observed_on = settlement_day - timedelta(days=index % 2)
        evidence_bytes = f"dossier rental contract fixture {tag} {index}\n".encode()
        evidence_digest = sha256(evidence_bytes).hexdigest()
        evidence_rel = f"evidence/{evidence_digest}.txt"
        (archive_dir / evidence_rel).write_bytes(evidence_bytes)
        evidence_files[evidence_digest] = evidence_rel

        permission_bytes = f"dossier rental permission fixture {tag} {index}\n".encode()
        permission_digest = sha256(permission_bytes).hexdigest()
        permission_rel = f"permissions/{permission_digest}.txt"
        (archive_dir / permission_rel).write_bytes(permission_bytes)
        permission_files[permission_digest] = permission_rel
        if index == 0:
            first_permission_digest = permission_digest

        permission = {
            "grantor": f"dossier-rental-grantor-{tag}",
            "permission_reference": f"dossier-perm-{tag}-{index}",
            "permission_sha256": permission_digest,
            "covers_evidence_sha256": evidence_digest,
            "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
            "effective_on": str(today - timedelta(days=30)),
            "expires_on": str(today + timedelta(days=30)),
        }
        permission["attestation"] = {
            "key_id": grantor_key_id,
            "signer_reference": f"dossier-rental-grantor-{tag}",
            "signature": grantor_private.sign(canonical_permission_bytes(permission)).hex(),
        }
        body = {
            "sku": sku,
            "source_reference": f"dossier-source-{tag}-{index}",
            "observed_on": str(observed_on),
            "participant": f"dossier-participant-{tag}-{index:04d}",
            "price": f"{150 + index * 2}.00",
            "volume": "10.000000",
            "arm_length": True,
            "share_permission": True,
            "evidence_reference": f"dossier-contract-{tag}-{index}",
            "evidence_sha256": evidence_digest,
            "permission_evidence": permission,
        }
        created = client.post("/api/v1/oracle/rental-observations", json=body)
        assert created.status_code == 201, created.text
        obs_id = created.json()["id"]
        observation_ids.append(obs_id)
        for reviewer, token in (("reviewer-one", "token-one"), ("reviewer-two", "token-two")):
            rev = client.post(
                f"/api/v1/oracle/rental-observations/{obs_id}/review",
                headers={"Authorization": f"Bearer {token}"},
                json={"decision": "accept", "evidence_reference": f"dossier-rev-{tag}-{reviewer}-{index}"},
            )
            assert rev.status_code == 201, rev.text

    settled = client.post("/api/v1/oracle/rental-ticks", json={
        "sku": sku,
        "day": str(settlement_day),
        "observation_ids": observation_ids,
    })
    assert settled.status_code == 201, settled.text

    # Record a signed withdrawal effective today for the first permission digest
    revocation = {
        "format": REVOCATION_FORMAT,
        "grantor": f"dossier-rental-grantor-{tag}",
        "permission_sha256": first_permission_digest,
        "revocation_reference": f"dossier-withdrawal-{tag}-001",
        "revoked_uses": ["credit_decision", "index"],
        "effective_on": str(today),
        "reported_signed_on": str(today),
    }
    revocation["attestation"] = {
        "key_id": grantor_key_id,
        "signer_reference": f"dossier-rental-grantor-{tag}",
        "signature": grantor_private.sign(canonical_revocation_bytes(revocation)).hex(),
    }
    rec_rev = client.post(
        "/api/v1/oracle/permission-revocations",
        json={k: v for k, v in revocation.items() if k != "format"},
    )
    assert rec_rev.status_code == 201, rec_rev.text

    bundle_data = client.get(
        f"/api/v1/oracle/indices/rental_dscr/{sku}/signed-bundle"
    ).json()
    witness_data = client.get(
        f"/api/v1/oracle/indices/rental_dscr/{sku}/rental-witness/{settlement_day}",
        headers={"Authorization": "Bearer token-one"},
    ).json()
    platform_trust = create_bundle(client.get("/api/v1/attestations/public-keys").json())

    bundle_raw = json.dumps(bundle_data, sort_keys=True).encode("utf-8")
    witness_raw = json.dumps(witness_data, sort_keys=True).encode("utf-8")
    revocation_raw = json.dumps(revocation, sort_keys=True).encode("utf-8")

    bundle_sha = sha256(bundle_raw).hexdigest()
    witness_sha = sha256(witness_raw).hexdigest()
    revocation_sha = sha256(revocation_raw).hexdigest()

    (archive_dir / "bundle.json").write_bytes(bundle_raw)
    (archive_dir / "witness.json").write_bytes(witness_raw)
    rev_rel = f"revocations/{revocation_sha}.json"
    (archive_dir / rev_rel).write_bytes(revocation_raw)

    base_entry = {
        "bundle_path": "bundle.json",
        "bundle_sha256": bundle_sha,
        "witness_path": "witness.json",
        "witness_sha256": witness_sha,
        "evidence_files": evidence_files,
        "permission_files": permission_files,
    }
    history_entry = {
        **base_entry,
        "permission_history": True,
        "permission_evaluated_on": str(today + timedelta(days=60)),
        "permission_revocation_files": [
            {"path": rev_rel, "sha256": revocation_sha},
        ],
    }
    return {
        "archive_dir": archive_dir,
        "base_entry": base_entry,
        "history_entry": history_entry,
        "platform_trust": platform_trust,
        "permission_bundle": permission_bundle,
        "permission_bundle_digest": permission_bundle_digest,
        "observation_ids": observation_ids,
        "today": today,
    }


def test_rental_dossier_link_active_fails_closed_and_history_replays_deterministically(
    client, monkeypatch, tmp_path
):
    ctx = _build_settled_rental_dossier(client, monkeypatch, tmp_path, tag="replay")

    # Active mode must fail closed because witness contains an effective signed withdrawal
    with pytest.raises(ValueError, match="effective signed withdrawal"):
        verify_rental_oracle_dossier_entry(
            ctx["base_entry"],
            archive_dir=ctx["archive_dir"],
            trust_bundle=ctx["platform_trust"],
            permission_trust_bundle=ctx["permission_bundle"],
            permission_trust_bundle_sha256=ctx["permission_bundle_digest"],
        )

    # Historical permission_history mode passes and yields deterministic replay_report_sha256
    result_first = verify_rental_oracle_dossier_entry(
        ctx["history_entry"],
        archive_dir=ctx["archive_dir"],
        trust_bundle=ctx["platform_trust"],
        permission_trust_bundle=ctx["permission_bundle"],
        permission_trust_bundle_sha256=ctx["permission_bundle_digest"],
    )
    result_second = verify_rental_oracle_dossier_entry(
        ctx["history_entry"],
        archive_dir=ctx["archive_dir"],
        trust_bundle=ctx["platform_trust"],
        permission_trust_bundle=ctx["permission_bundle"],
        permission_trust_bundle_sha256=ctx["permission_bundle_digest"],
    )

    assert result_first == result_second
    assert result_first["format"] == FORMAT
    assert result_first["bundle_sha256"] == ctx["history_entry"]["bundle_sha256"]
    assert result_first["witness_sha256"] == ctx["history_entry"]["witness_sha256"]
    assert result_first["tick_sha256"] == result_first["replay_report"]["tick_sha256"]
    assert result_first["replay_report_sha256"] == result_second["replay_report_sha256"]
    assert len(result_first["replay_report_sha256"]) == 64
    assert result_first["institutional_acceptance"] is False
    assert result_first["scope"] == SCOPE

    ph = result_first["replay_report"]["permission_history"]
    assert ph["evaluation_date"] == str(ctx["today"] + timedelta(days=60))
    assert ph["withdrawal_claim_count"] == 1
    by_obs = {item["observation_id"]: item for item in ph["permission_claims"]}
    assert by_obs[ctx["observation_ids"][0]]["permission_state"] == "EXPIRED_PERMISSION_CLAIM"
    assert by_obs[ctx["observation_ids"][0]]["withdrawal_state"] == "EFFECTIVE_SIGNED_WITHDRAWAL_CLAIM"


def test_rental_dossier_link_rejects_path_traversal_and_altered_bytes(
    client, monkeypatch, tmp_path
):
    ctx = _build_settled_rental_dossier(client, monkeypatch, tmp_path, tag="tamper")
    archive_dir = ctx["archive_dir"]

    # 1. Path traversal escape via ../ and absolute path
    outside_file = tmp_path / "outside.json"
    outside_file.write_bytes(b"{}")

    traversal_entry = deepcopy(ctx["history_entry"])
    traversal_entry["bundle_path"] = "../outside.json"
    traversal_entry["bundle_sha256"] = sha256(b"{}").hexdigest()
    with pytest.raises(ValueError, match="escapes archive_dir"):
        verify_rental_oracle_dossier_entry(
            traversal_entry,
            archive_dir=archive_dir,
            trust_bundle=ctx["platform_trust"],
            permission_trust_bundle=ctx["permission_bundle"],
            permission_trust_bundle_sha256=ctx["permission_bundle_digest"],
        )

    abs_entry = deepcopy(ctx["history_entry"])
    abs_entry["witness_path"] = str(archive_dir / "witness.json")
    with pytest.raises(ValueError, match="relative path"):
        verify_rental_oracle_dossier_entry(
            abs_entry,
            archive_dir=archive_dir,
            trust_bundle=ctx["platform_trust"],
            permission_trust_bundle=ctx["permission_bundle"],
            permission_trust_bundle_sha256=ctx["permission_bundle_digest"],
        )

    # 2. Altered bundle bytes (fails SHA-256 check before JSON parsing)
    original_bundle = (archive_dir / "bundle.json").read_bytes()
    try:
        (archive_dir / "bundle.json").write_bytes(b"not-even-json")
        with pytest.raises(ValueError, match="bundle_path bytes do not match declared SHA-256"):
            verify_rental_oracle_dossier_entry(
                ctx["history_entry"],
                archive_dir=archive_dir,
                trust_bundle=ctx["platform_trust"],
                permission_trust_bundle=ctx["permission_bundle"],
                permission_trust_bundle_sha256=ctx["permission_bundle_digest"],
            )
    finally:
        (archive_dir / "bundle.json").write_bytes(original_bundle)

    # 3. Altered witness bytes (fails SHA-256 check before JSON parsing)
    original_witness = (archive_dir / "witness.json").read_bytes()
    try:
        (archive_dir / "witness.json").write_bytes(original_witness + b" ")
        with pytest.raises(ValueError, match="witness_path bytes do not match declared SHA-256"):
            verify_rental_oracle_dossier_entry(
                ctx["history_entry"],
                archive_dir=archive_dir,
                trust_bundle=ctx["platform_trust"],
                permission_trust_bundle=ctx["permission_bundle"],
                permission_trust_bundle_sha256=ctx["permission_bundle_digest"],
            )
    finally:
        (archive_dir / "witness.json").write_bytes(original_witness)

    # 4. Altered evidence bytes
    first_ev_digest, first_ev_rel = next(iter(ctx["history_entry"]["evidence_files"].items()))
    ev_path = archive_dir / first_ev_rel
    original_ev = ev_path.read_bytes()
    try:
        ev_path.write_bytes(original_ev + b"tampered")
        with pytest.raises(ValueError, match="bytes do not match declared SHA-256"):
            verify_rental_oracle_dossier_entry(
                ctx["history_entry"],
                archive_dir=archive_dir,
                trust_bundle=ctx["platform_trust"],
                permission_trust_bundle=ctx["permission_bundle"],
                permission_trust_bundle_sha256=ctx["permission_bundle_digest"],
            )
    finally:
        ev_path.write_bytes(original_ev)
