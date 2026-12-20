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
from packages.reviewer.institutional_handoff import (
    MANIFEST_FORMAT,
    OPEN_EXTERNAL_GATES,
    REPORT_FORMAT,
    SCOPE,
    main,
    verify_institutional_handoff,
)
from packages.reviewer.signing_trust import create_bundle
from packages.reviewer.worm_audit_archive import build_worm_audit_segment


def _audit_record(request_id: str, attempted_at: str, *, workspace: str = "workspace-handoff") -> dict:
    return {
        "request_id": request_id,
        "principal": "officer-1",
        "workspace_id": workspace,
        "method": "POST",
        "resource": "/api/v1/deals",
        "decision": "ALLOW",
        "policy_version": "workspace-access/1",
        "attempted_at": attempted_at,
        "response_status": 201,
        "socket_close_code": None,
        "outcome_decision": "ALLOW",
        "outcome_trace": {
            "principal": "officer-1",
            "workspace_id": workspace,
            "method": "POST",
            "resource": "/api/v1/deals",
            "policy_version": "workspace-access/1",
        },
        "completed_at": attempted_at,
        "idempotency_reserved": False,
        "resource_links": [
            {
                "workspace_id": workspace,
                "action": "create_deal",
                "resource_type": "deal",
                "resource_id": f"deal-{request_id}",
                "principal": "officer-1",
                "occurred_at": attempted_at,
            }
        ],
    }


def _audit_export_payload(
    request_ids: list[tuple[str, str]],
    *,
    workspace: str = "workspace-handoff",
) -> dict:
    records = [_audit_record(req_id, ts, workspace=workspace) for req_id, ts in request_ids]
    return {
        "format": "computecredit-access-audit-export/1",
        "pages": [
            {
                "cursor": None,
                "records": records,
                "next_cursor": None,
            }
        ],
    }


def _build_synthetic_handoff(client, monkeypatch, tmp_path, *, tag: str) -> dict:
    grantor_private = Ed25519PrivateKey.from_private_bytes(b"\x79" * 32)
    grantor_public = grantor_private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    grantor_key_id = sha256(grantor_public).hexdigest()[:16]
    permission_bundle = {
        "format": "computecredit-oracle-permission-trust/1",
        "keys": [
            {
                "key_id": grantor_key_id,
                "grantor_reference": f"handoff-rental-grantor-{tag}",
                "public_key_hex": grantor_public.hex(),
                "status": "active",
            }
        ],
    }
    permission_bundle_path = tmp_path / f"permission-trust-{tag}.json"
    permission_bundle_raw = json.dumps(
        permission_bundle, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    permission_bundle_path.write_bytes(permission_bundle_raw)
    permission_bundle_sha = sha256(permission_bundle_raw).hexdigest()

    monkeypatch.setenv("ORACLE_PERMISSION_TRUST_BUNDLE_PATH", str(permission_bundle_path))
    monkeypatch.setenv("ORACLE_PERMISSION_TRUST_BUNDLE_SHA256", permission_bundle_sha)
    monkeypatch.setenv(
        "CUSTODIANS",
        json.dumps({"reviewer-one": "token-one", "reviewer-two": "token-two"}),
    )

    handoff_dir = tmp_path / f"handoff-{tag}"
    (handoff_dir / "rental" / "evidence").mkdir(parents=True)
    (handoff_dir / "rental" / "permissions").mkdir(parents=True)
    (handoff_dir / "rental" / "revocations").mkdir(parents=True)
    (handoff_dir / "worm").mkdir(parents=True)

    today = datetime.now(timezone.utc).date()
    settlement_day = today - timedelta(days=1)
    sku = f"TEST-H200-HANDOFF-{tag.upper()}"
    observation_ids: list[str] = []
    evidence_files: dict[str, str] = {}
    permission_files: dict[str, str] = {}
    first_permission_digest: str | None = None

    for index in range(10):
        observed_on = settlement_day - timedelta(days=index % 2)
        evidence_bytes = f"handoff rental contract fixture {tag} {index}\n".encode("utf-8")
        evidence_digest = sha256(evidence_bytes).hexdigest()
        evidence_rel = f"rental/evidence/{evidence_digest}.txt"
        (handoff_dir / evidence_rel).write_bytes(evidence_bytes)
        evidence_files[evidence_digest] = evidence_rel

        permission_bytes = f"handoff rental permission fixture {tag} {index}\n".encode("utf-8")
        permission_digest = sha256(permission_bytes).hexdigest()
        permission_rel = f"rental/permissions/{permission_digest}.txt"
        (handoff_dir / permission_rel).write_bytes(permission_bytes)
        permission_files[permission_digest] = permission_rel
        if index == 0:
            first_permission_digest = permission_digest

        permission = {
            "grantor": f"handoff-rental-grantor-{tag}",
            "permission_reference": f"handoff-perm-{tag}-{index}",
            "permission_sha256": permission_digest,
            "covers_evidence_sha256": evidence_digest,
            "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
            "effective_on": str(today - timedelta(days=30)),
            "expires_on": str(today + timedelta(days=30)),
        }
        permission["attestation"] = {
            "key_id": grantor_key_id,
            "signer_reference": f"handoff-rental-grantor-{tag}",
            "signature": grantor_private.sign(canonical_permission_bytes(permission)).hex(),
        }
        body = {
            "sku": sku,
            "source_reference": f"handoff-source-{tag}-{index}",
            "observed_on": str(observed_on),
            "participant": f"handoff-participant-{tag}-{index:04d}",
            "price": f"{155 + index * 2}.00",
            "volume": "10.000000",
            "arm_length": True,
            "share_permission": True,
            "evidence_reference": f"handoff-contract-{tag}-{index}",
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
                json={
                    "decision": "accept",
                    "evidence_reference": f"handoff-rev-{tag}-{reviewer}-{index}",
                },
            )
            assert rev.status_code == 201, rev.text

    settled = client.post(
        "/api/v1/oracle/rental-ticks",
        json={"sku": sku, "day": str(settlement_day), "observation_ids": observation_ids},
    )
    assert settled.status_code == 201, settled.text

    revocation = {
        "format": REVOCATION_FORMAT,
        "grantor": f"handoff-rental-grantor-{tag}",
        "permission_sha256": first_permission_digest,
        "revocation_reference": f"handoff-withdrawal-{tag}-001",
        "revoked_uses": ["credit_decision", "index"],
        "effective_on": str(today),
        "reported_signed_on": str(today),
    }
    revocation["attestation"] = {
        "key_id": grantor_key_id,
        "signer_reference": f"handoff-rental-grantor-{tag}",
        "signature": grantor_private.sign(canonical_revocation_bytes(revocation)).hex(),
    }
    rec_rev = client.post(
        "/api/v1/oracle/permission-revocations",
        json={k: v for k, v in revocation.items() if k != "format"},
    )
    assert rec_rev.status_code == 201, rec_rev.text

    bundle_data = client.get(f"/api/v1/oracle/indices/rental_dscr/{sku}/signed-bundle").json()
    witness_data = client.get(
        f"/api/v1/oracle/indices/rental_dscr/{sku}/rental-witness/{settlement_day}",
        headers={"Authorization": "Bearer token-one"},
    ).json()

    signing_trust_bundle = create_bundle(client.get("/api/v1/attestations/public-keys").json())
    signing_trust_path = tmp_path / f"signing-trust-{tag}.json"
    signing_trust_raw = (json.dumps(signing_trust_bundle, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    signing_trust_path.write_bytes(signing_trust_raw)
    signing_trust_sha = sha256(signing_trust_raw).hexdigest()

    bundle_raw = json.dumps(bundle_data, sort_keys=True).encode("utf-8")
    witness_raw = json.dumps(witness_data, sort_keys=True).encode("utf-8")
    revocation_raw = json.dumps(revocation, sort_keys=True).encode("utf-8")
    bundle_sha = sha256(bundle_raw).hexdigest()
    witness_sha = sha256(witness_raw).hexdigest()
    revocation_sha = sha256(revocation_raw).hexdigest()

    (handoff_dir / "rental" / "bundle.json").write_bytes(bundle_raw)
    (handoff_dir / "rental" / "witness.json").write_bytes(witness_raw)
    rev_rel = f"rental/revocations/{revocation_sha}.json"
    (handoff_dir / rev_rel).write_bytes(revocation_raw)

    rental_entry = {
        "bundle_path": "rental/bundle.json",
        "bundle_sha256": bundle_sha,
        "witness_path": "rental/witness.json",
        "witness_sha256": witness_sha,
        "evidence_files": evidence_files,
        "permission_files": permission_files,
        "permission_history": True,
        "permission_evaluated_on": str(today + timedelta(days=60)),
        "permission_revocation_files": [{"path": rev_rel, "sha256": revocation_sha}],
    }

    # Build a 2-segment hash-chained WORM audit archive
    seg1 = build_worm_audit_segment(
        _audit_export_payload(
            [
                ("req-102", "2026-12-06T12:01:02Z"),
                ("req-101", "2026-12-06T12:01:01Z"),
            ],
            workspace=f"workspace-{tag}",
        ),
        sequence=1,
    )
    seg2 = build_worm_audit_segment(
        _audit_export_payload(
            [("req-201", "2026-12-06T12:02:01Z")],
            workspace=f"workspace-{tag}",
        ),
        sequence=2,
        previous_segment_sha256=seg1["segment_sha256"],
    )
    seg1_raw = json.dumps(seg1, sort_keys=True, indent=2).encode("utf-8")
    seg2_raw = json.dumps(seg2, sort_keys=True, indent=2).encode("utf-8")
    seg1_sha = sha256(seg1_raw).hexdigest()
    seg2_sha = sha256(seg2_raw).hexdigest()
    (handoff_dir / "worm" / "seg1.json").write_bytes(seg1_raw)
    (handoff_dir / "worm" / "seg2.json").write_bytes(seg2_raw)

    manifest = {
        "format": MANIFEST_FORMAT,
        "handoff_id": f"handoff-2026-{tag}",
        "institution_ref": f"inst-credit-committee-{tag}",
        "rental_oracle_replays": [rental_entry],
        "worm_audit_segments": [
            {"path": "worm/seg1.json", "sha256": seg1_sha},
            {"path": "worm/seg2.json", "sha256": seg2_sha},
        ],
    }
    manifest_path = handoff_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")

    return {
        "handoff_dir": handoff_dir,
        "manifest": manifest,
        "manifest_path": manifest_path,
        "signing_trust_bundle": signing_trust_bundle,
        "signing_trust_path": signing_trust_path,
        "signing_trust_sha": signing_trust_sha,
        "permission_bundle": permission_bundle,
        "permission_bundle_path": permission_bundle_path,
        "permission_bundle_sha": permission_bundle_sha,
        "seg1": seg1,
        "seg2": seg2,
    }


def test_institutional_handoff_programmatic_and_cli_deterministic(
    client, monkeypatch, tmp_path, capsys
):
    ctx = _build_synthetic_handoff(client, monkeypatch, tmp_path, tag="ok")

    report_first = verify_institutional_handoff(
        ctx["manifest"],
        handoff_dir=ctx["handoff_dir"],
        signing_trust_bundle=ctx["signing_trust_bundle"],
        signing_trust_bundle_sha256=ctx["signing_trust_sha"],
        permission_trust_bundle=ctx["permission_bundle"],
        permission_trust_bundle_sha256=ctx["permission_bundle_sha"],
    )
    report_second = verify_institutional_handoff(
        ctx["manifest"],
        handoff_dir=ctx["handoff_dir"],
        signing_trust_bundle=ctx["signing_trust_bundle"],
        signing_trust_bundle_sha256=ctx["signing_trust_sha"],
        permission_trust_bundle=ctx["permission_bundle"],
        permission_trust_bundle_sha256=ctx["permission_bundle_sha"],
    )

    assert report_first == report_second
    assert report_first["format"] == REPORT_FORMAT
    assert report_first["handoff_id"] == "handoff-2026-ok"
    assert report_first["institution_ref"] == "inst-credit-committee-ok"
    assert report_first["signing_trust_bundle_sha256"] == ctx["signing_trust_sha"]
    assert report_first["permission_trust_bundle_sha256"] == ctx["permission_bundle_sha"]
    assert report_first["verified_section_count"] == 2
    assert report_first["institutional_acceptance"] is False
    assert report_first["open_external_gates"] == list(OPEN_EXTERNAL_GATES)
    assert len(report_first["open_external_gates"]) == 5
    assert report_first["scope"] == SCOPE
    assert len(report_first["handoff_report_sha256"]) == 64

    assert len(report_first["rental_oracle_replays"]) == 1
    rental_summary = report_first["rental_oracle_replays"][0]
    assert len(rental_summary["tick_sha256"]) == 64
    assert len(rental_summary["replay_report_sha256"]) == 64

    worm_summary = report_first["worm_audit_chain"]
    assert worm_summary["segment_count"] == 2
    assert worm_summary["total_records"] == 3
    assert worm_summary["head_segment_sha256"] == ctx["seg2"]["segment_sha256"]

    # CLI verification produces identical deterministic report and exit code 0
    rc = main(
        [
            str(ctx["manifest_path"]),
            "--signing-trust-bundle",
            str(ctx["signing_trust_path"]),
            "--signing-trust-bundle-sha256",
            ctx["signing_trust_sha"],
            "--permission-trust-bundle",
            str(ctx["permission_bundle_path"]),
            "--permission-trust-bundle-sha256",
            ctx["permission_bundle_sha"],
        ]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    cli_report = json.loads(captured.out)
    assert cli_report == report_first
    assert cli_report["handoff_report_sha256"] == report_first["handoff_report_sha256"]


def test_institutional_handoff_rejects_empty_traversal_tamper_and_broken_chain(
    client, monkeypatch, tmp_path, capsys
):
    ctx = _build_synthetic_handoff(client, monkeypatch, tmp_path, tag="reject")
    handoff_dir = ctx["handoff_dir"]

    # 1. Empty manifest (no non-empty sections)
    empty_manifest = {
        "format": MANIFEST_FORMAT,
        "handoff_id": "handoff-empty",
        "institution_ref": "inst-empty",
        "rental_oracle_replays": [],
        "worm_audit_segments": [],
    }
    with pytest.raises(ValueError, match="at least one non-empty section"):
        verify_institutional_handoff(
            empty_manifest,
            handoff_dir=handoff_dir,
            signing_trust_bundle=ctx["signing_trust_bundle"],
            signing_trust_bundle_sha256=ctx["signing_trust_sha"],
            permission_trust_bundle=ctx["permission_bundle"],
            permission_trust_bundle_sha256=ctx["permission_bundle_sha"],
        )

    # 2. ../ path traversal in WORM segment and rental replay
    outside_file = tmp_path / "outside.json"
    outside_file.write_bytes(b"{}")
    outside_sha = sha256(b"{}").hexdigest()

    worm_traversal = deepcopy(ctx["manifest"])
    worm_traversal["worm_audit_segments"][0] = {
        "path": "../outside.json",
        "sha256": outside_sha,
    }
    with pytest.raises(ValueError, match="escapes handoff_dir"):
        verify_institutional_handoff(
            worm_traversal,
            handoff_dir=handoff_dir,
            signing_trust_bundle=ctx["signing_trust_bundle"],
            signing_trust_bundle_sha256=ctx["signing_trust_sha"],
            permission_trust_bundle=ctx["permission_bundle"],
            permission_trust_bundle_sha256=ctx["permission_bundle_sha"],
        )

    rental_traversal = deepcopy(ctx["manifest"])
    rental_traversal["rental_oracle_replays"][0]["bundle_path"] = "../outside.json"
    rental_traversal["rental_oracle_replays"][0]["bundle_sha256"] = outside_sha
    with pytest.raises(ValueError, match="escapes archive_dir"):
        verify_institutional_handoff(
            rental_traversal,
            handoff_dir=handoff_dir,
            signing_trust_bundle=ctx["signing_trust_bundle"],
            signing_trust_bundle_sha256=ctx["signing_trust_sha"],
            permission_trust_bundle=ctx["permission_bundle"],
            permission_trust_bundle_sha256=ctx["permission_bundle_sha"],
        )

    # 3. Altered WORM segment bytes (fails SHA-256 check before JSON parsing)
    seg2_path = handoff_dir / "worm" / "seg2.json"
    original_seg2_bytes = seg2_path.read_bytes()
    try:
        seg2_path.write_bytes(b"not-json-tampered-worm-segment")
        with pytest.raises(ValueError, match="bytes do not match declared SHA-256"):
            verify_institutional_handoff(
                ctx["manifest"],
                handoff_dir=handoff_dir,
                signing_trust_bundle=ctx["signing_trust_bundle"],
                signing_trust_bundle_sha256=ctx["signing_trust_sha"],
                permission_trust_bundle=ctx["permission_bundle"],
                permission_trust_bundle_sha256=ctx["permission_bundle_sha"],
            )
    finally:
        seg2_path.write_bytes(original_seg2_bytes)

    # 4. Broken WORM chain linkage (valid file SHA-256 on disk, wrong previous_segment_sha256)
    broken_seg2 = build_worm_audit_segment(
        _audit_export_payload(
            [("req-202", "2026-12-06T12:03:01Z")],
            workspace="workspace-reject",
        ),
        sequence=2,
        previous_segment_sha256="0" * 64,
    )
    broken_seg2_raw = json.dumps(broken_seg2, sort_keys=True, indent=2).encode("utf-8")
    broken_seg2_sha = sha256(broken_seg2_raw).hexdigest()
    (handoff_dir / "worm" / "seg2_broken.json").write_bytes(broken_seg2_raw)
    broken_chain_manifest = deepcopy(ctx["manifest"])
    broken_chain_manifest["worm_audit_segments"][1] = {
        "path": "worm/seg2_broken.json",
        "sha256": broken_seg2_sha,
    }
    with pytest.raises(ValueError, match="previous_segment_sha256 does not link"):
        verify_institutional_handoff(
            broken_chain_manifest,
            handoff_dir=handoff_dir,
            signing_trust_bundle=ctx["signing_trust_bundle"],
            signing_trust_bundle_sha256=ctx["signing_trust_sha"],
            permission_trust_bundle=ctx["permission_bundle"],
            permission_trust_bundle_sha256=ctx["permission_bundle_sha"],
        )

    # 5. Altered rental evidence bytes (fails pre-parse SHA-256 check, both programmatically and via CLI)
    first_ev_rel = next(iter(ctx["manifest"]["rental_oracle_replays"][0]["evidence_files"].values()))
    ev_path = handoff_dir / first_ev_rel
    original_ev_bytes = ev_path.read_bytes()
    try:
        ev_path.write_bytes(original_ev_bytes + b"tampered")
        with pytest.raises(ValueError, match="bytes do not match declared SHA-256"):
            verify_institutional_handoff(
                ctx["manifest"],
                handoff_dir=handoff_dir,
                signing_trust_bundle=ctx["signing_trust_bundle"],
                signing_trust_bundle_sha256=ctx["signing_trust_sha"],
                permission_trust_bundle=ctx["permission_bundle"],
                permission_trust_bundle_sha256=ctx["permission_bundle_sha"],
            )

        rc_bad = main(
            [
                str(ctx["manifest_path"]),
                "--signing-trust-bundle",
                str(ctx["signing_trust_path"]),
                "--signing-trust-bundle-sha256",
                ctx["signing_trust_sha"],
                "--permission-trust-bundle",
                str(ctx["permission_bundle_path"]),
                "--permission-trust-bundle-sha256",
                ctx["permission_bundle_sha"],
            ]
        )
        captured_bad = capsys.readouterr()
        assert rc_bad == 1
        assert "INVALID:" in captured_bad.err
    finally:
        ev_path.write_bytes(original_ev_bytes)


def test_institutional_handoff_verifies_and_rejects_tampered_wave2_tabletop_replays(tmp_path):
    from packages.quant_kernel.wave2_tabletop import run_tabletop_rehearsal
    from packages.reviewer.signing_trust import ROLES

    keys = []
    for idx, role in enumerate(ROLES):
        priv = Ed25519PrivateKey.from_private_bytes(bytes([0x51 + idx]) * 32)
        pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        keys.append(
            {
                "role": role,
                "algorithm": "Ed25519",
                "key_id": sha256(pub).hexdigest()[:16],
                "public_key_hex": pub.hex(),
                "status": "active",
            }
        )
    trust_bundle = create_bundle({"keys": keys})
    trust_sha = sha256(json.dumps(trust_bundle, sort_keys=True).encode("utf-8")).hexdigest()

    handoff_dir = tmp_path / "tabletop-handoff"
    (handoff_dir / "tabletop").mkdir(parents=True)

    rehearsal = run_tabletop_rehearsal("colo_step_in_tabletop")
    rehearsal_raw = json.dumps(rehearsal, sort_keys=True, indent=2).encode("utf-8")
    rehearsal_sha = sha256(rehearsal_raw).hexdigest()
    (handoff_dir / "tabletop" / "step_in.json").write_bytes(rehearsal_raw)

    manifest = {
        "format": MANIFEST_FORMAT,
        "handoff_id": "handoff-tabletop-01",
        "institution_ref": "synthetic-lender-alpha",
        "wave2_tabletop_replays": [
            {"path": "tabletop/step_in.json", "sha256": rehearsal_sha}
        ],
    }

    report = verify_institutional_handoff(
        manifest,
        handoff_dir=handoff_dir,
        signing_trust_bundle=trust_bundle,
        signing_trust_bundle_sha256=trust_sha,
    )
    assert report["format"] == REPORT_FORMAT
    assert report["verified_section_count"] == 1
    assert report["institutional_acceptance"] is False
    assert len(report["wave2_tabletop_replays"]) == 1
    assert report["wave2_tabletop_replays"][0]["scenario_id"] == "colo_step_in_tabletop"
    assert report["wave2_tabletop_replays"][0]["artifact_sha256"] == rehearsal["artifact_sha256"]

    # Tamper with an outcome cent and update file sha256 — deterministic replay must still fail closed
    tampered = deepcopy(rehearsal)
    tampered["outcomes"]["step_in_net_recovery_cents"] += 100
    tampered_raw = json.dumps(tampered, sort_keys=True, indent=2).encode("utf-8")
    (handoff_dir / "tabletop" / "step_in_tampered.json").write_bytes(tampered_raw)
    bad_manifest = deepcopy(manifest)
    bad_manifest["wave2_tabletop_replays"][0] = {
        "path": "tabletop/step_in_tampered.json",
        "sha256": sha256(tampered_raw).hexdigest(),
    }
    with pytest.raises(ValueError, match="artifact_sha256 mismatch"):
        verify_institutional_handoff(
            bad_manifest,
            handoff_dir=handoff_dir,
            signing_trust_bundle=trust_bundle,
            signing_trust_bundle_sha256=trust_sha,
        )

    # Signed Ed25519 tabletop rehearsal verified against pinned trust bundle
    import asyncio
    from apps.api.security.attestation import public_key_info, sign_digest

    live_trust = create_bundle({"keys": [public_key_info(r) for r in ROLES]})
    live_trust_sha = sha256(json.dumps(live_trust, sort_keys=True).encode("utf-8")).hexdigest()
    signed_rehearsal = {
        **rehearsal,
        "attestation": asyncio.run(sign_digest(rehearsal["artifact_sha256"], role="credit_officer")),
    }
    signed_raw = json.dumps(signed_rehearsal, sort_keys=True, indent=2).encode("utf-8")
    (handoff_dir / "tabletop" / "step_in_signed.json").write_bytes(signed_raw)
    signed_manifest = deepcopy(manifest)
    signed_manifest["wave2_tabletop_replays"][0] = {
        "path": "tabletop/step_in_signed.json",
        "sha256": sha256(signed_raw).hexdigest(),
    }
    signed_report = verify_institutional_handoff(
        signed_manifest,
        handoff_dir=handoff_dir,
        signing_trust_bundle=live_trust,
        signing_trust_bundle_sha256=live_trust_sha,
    )
    assert signed_report["wave2_tabletop_replays"][0]["attestation_verified"] is True
    assert signed_report["wave2_tabletop_replays"][0]["trust_status"] == "TRUSTED_ACTIVE_KEY"
    assert signed_report["institutional_acceptance"] is False

    # Same signed rehearsal against an unrelated trust bundle must fail closed
    with pytest.raises(ValueError, match="not in the signing trust bundle"):
        verify_institutional_handoff(
            signed_manifest,
            handoff_dir=handoff_dir,
            signing_trust_bundle=trust_bundle,
            signing_trust_bundle_sha256=trust_sha,
        )
