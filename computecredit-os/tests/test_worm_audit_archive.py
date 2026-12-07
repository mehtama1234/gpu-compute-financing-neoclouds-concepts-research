from copy import deepcopy
from hashlib import sha256
import json

import pytest

from apps.api.security.attestation import ROLES, public_key_info
from packages.reviewer.signing_trust import create_bundle
from packages.reviewer.worm_audit_archive import (
    FORMAT,
    SCOPE,
    VERIFICATION_FORMAT,
    build_worm_audit_segment,
    main,
    verify_worm_audit_chain,
)


def _record(request_id: str, attempted_at: str, *, workspace: str = "workspace-a") -> dict:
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


def _export_payload(
    request_ids: list[tuple[str, str]],
    *,
    workspace: str = "workspace-a",
) -> dict:
    records = [_record(req_id, ts, workspace=workspace) for req_id, ts in request_ids]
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


def _trust_bundle() -> dict:
    return create_bundle({"keys": [public_key_info(role) for role in ROLES]})


def _build_three_segment_chain(*, workspace: str = "workspace-a") -> list[dict]:
    export1 = _export_payload(
        [
            ("req-102", "2026-12-05T12:01:02Z"),
            ("req-101", "2026-12-05T12:01:01Z"),
        ],
        workspace=workspace,
    )
    export2 = _export_payload(
        [
            ("req-201", "2026-12-05T12:02:01Z"),
        ],
        workspace=workspace,
    )
    export3 = _export_payload(
        [
            ("req-302", "2026-12-05T12:03:02Z"),
            ("req-301", "2026-12-05T12:03:01Z"),
        ],
        workspace=workspace,
    )
    seg1 = build_worm_audit_segment(export1, sequence=1)
    seg2 = build_worm_audit_segment(
        export2, sequence=2, previous_segment_sha256=seg1["segment_sha256"]
    )
    seg3 = build_worm_audit_segment(
        export3, sequence=3, previous_segment_sha256=seg2["segment_sha256"]
    )
    return [seg1, seg2, seg3]


def test_build_and_verify_three_segment_worm_audit_chain():
    segments = _build_three_segment_chain()
    bundle = _trust_bundle()

    assert segments[0]["header"]["format"] == FORMAT
    assert segments[0]["header"]["previous_segment_sha256"] is None
    assert segments[1]["header"]["previous_segment_sha256"] == segments[0]["segment_sha256"]
    assert segments[2]["header"]["previous_segment_sha256"] == segments[1]["segment_sha256"]
    assert segments[0]["institutional_acceptance"] is False
    assert segments[0]["scope"] == SCOPE

    summary = verify_worm_audit_chain(segments, trust_bundle=bundle)
    assert summary == {
        "format": VERIFICATION_FORMAT,
        "workspace_id": "workspace-a",
        "segment_count": 3,
        "total_records": 5,
        "head_segment_sha256": segments[2]["segment_sha256"],
        "institutional_acceptance": False,
        "scope": SCOPE,
    }


def test_build_worm_audit_segment_enforces_sequence_and_link_rules():
    export = _export_payload([("req-1", "2026-12-05T12:00:01Z")])

    with pytest.raises(ValueError, match="sequence must be an integer >= 1"):
        build_worm_audit_segment(export, sequence=0)

    with pytest.raises(ValueError, match="must be None when sequence == 1"):
        build_worm_audit_segment(export, sequence=1, previous_segment_sha256="a" * 64)

    with pytest.raises(ValueError, match="64-character lowercase hex"):
        build_worm_audit_segment(export, sequence=2, previous_segment_sha256=None)

    with pytest.raises(ValueError, match="64-character lowercase hex"):
        build_worm_audit_segment(export, sequence=2, previous_segment_sha256="A" * 64)


def test_verify_worm_audit_chain_rejects_mutated_record():
    segments = _build_three_segment_chain()
    bundle = _trust_bundle()

    tampered = deepcopy(segments)
    tampered[1]["export"]["pages"][0]["records"][0]["principal"] = "evil-actor"
    tampered[1]["export"]["pages"][0]["records"][0]["outcome_trace"]["principal"] = "evil-actor"
    tampered[1]["export"]["pages"][0]["records"][0]["resource_links"][0]["principal"] = "evil-actor"

    with pytest.raises(ValueError, match="export_sha256 does not match"):
        verify_worm_audit_chain(tampered, trust_bundle=bundle)


def test_verify_worm_audit_chain_rejects_dropped_middle_segment():
    seg1, _seg2, seg3 = _build_three_segment_chain()
    bundle = _trust_bundle()

    with pytest.raises(ValueError, match="sequence .* does not match expected position"):
        verify_worm_audit_chain([seg1, seg3], trust_bundle=bundle)


def test_verify_worm_audit_chain_rejects_reordered_segments():
    seg1, seg2, seg3 = _build_three_segment_chain()
    bundle = _trust_bundle()

    with pytest.raises(ValueError, match="sequence .* does not match expected position"):
        verify_worm_audit_chain([seg1, seg3, seg2], trust_bundle=bundle)

    with pytest.raises(ValueError, match="sequence .* does not match expected position"):
        verify_worm_audit_chain([seg2, seg1], trust_bundle=bundle)


def test_verify_worm_audit_chain_rejects_cross_workspace_segments():
    seg1 = build_worm_audit_segment(
        _export_payload([("req-1", "2026-12-05T12:00:01Z")], workspace="workspace-a"),
        sequence=1,
    )
    seg2_wrong_ws = build_worm_audit_segment(
        _export_payload([("req-2", "2026-12-05T12:01:01Z")], workspace="workspace-b"),
        sequence=2,
        previous_segment_sha256=seg1["segment_sha256"],
    )
    bundle = _trust_bundle()

    with pytest.raises(ValueError, match="different workspace"):
        verify_worm_audit_chain([seg1, seg2_wrong_ws], trust_bundle=bundle)


def test_verify_worm_audit_chain_rejects_forged_signature_and_empty_chain():
    segments = _build_three_segment_chain()
    bundle = _trust_bundle()

    forged = deepcopy(segments)
    orig_sig = forged[2]["attestation"]["signature_hex"]
    flipped = ("0" if orig_sig[0] != "0" else "1") + orig_sig[1:]
    forged[2]["attestation"]["signature_hex"] = flipped

    with pytest.raises(ValueError, match="Invalid Ed25519 attestation signature"):
        verify_worm_audit_chain(forged, trust_bundle=bundle)

    with pytest.raises(ValueError, match="non-empty list"):
        verify_worm_audit_chain([], trust_bundle=bundle)


def test_cli_verify_accepts_valid_chain_and_rejects_tamper(tmp_path, capsys):
    segments = _build_three_segment_chain()
    bundle = _trust_bundle()

    bundle_path = tmp_path / "trust-bundle.json"
    bundle_bytes = (json.dumps(bundle, indent=2, sort_keys=True) + "\n").encode("utf-8")
    bundle_path.write_bytes(bundle_bytes)
    bundle_sha = sha256(bundle_bytes).hexdigest()

    seg_paths = []
    for idx, seg in enumerate(segments, start=1):
        path = tmp_path / f"seg{idx}.json"
        path.write_text(json.dumps(seg, indent=2, sort_keys=True), encoding="utf-8")
        seg_paths.append(str(path))

    rc = main(
        [
            "verify",
            *seg_paths,
            "--trust-bundle",
            str(bundle_path),
            "--trust-bundle-sha256",
            bundle_sha,
        ]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    report = json.loads(captured.out)
    assert report["format"] == VERIFICATION_FORMAT
    assert report["segment_count"] == 3
    assert report["total_records"] == 5
    assert report["workspace_id"] == "workspace-a"
    assert report["trust_bundle_sha256"] == bundle_sha
    assert report["institutional_acceptance"] is False

    # Tamper with segment 2 on disk and verify CLI exits non-zero
    tampered_seg2 = deepcopy(segments[1])
    tampered_seg2["header"]["record_count"] = 999
    (tmp_path / "seg2.json").write_text(json.dumps(tampered_seg2), encoding="utf-8")

    rc_bad = main(
        [
            "verify",
            *seg_paths,
            "--trust-bundle",
            str(bundle_path),
            "--trust-bundle-sha256",
            bundle_sha,
        ]
    )
    captured_bad = capsys.readouterr()
    assert rc_bad == 1
    assert "INVALID:" in captured_bad.err
