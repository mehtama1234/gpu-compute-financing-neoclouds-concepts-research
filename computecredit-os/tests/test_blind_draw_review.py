"""End-to-end checks for the synthetic offline blind-draw exchange."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys
import time
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from packages.reviewer.blind_draw_review import prepare, compare
from packages.reviewer.blind_draw_review import (
    DrawResponse,
    _strict_json_loads,
    load_pinned_trust_bundle,
    sign_response,
    verify_response_signature,
)
from packages.reviewer.verify_blind_draw_challenge import validate as validate_challenge
from packages.reviewer.blind_draw_dossier import create_dossier, verify_dossier


ROOT = Path(__file__).resolve().parents[1]
CHALLENGE = ROOT / "fixtures/synthetic-blind-draw-challenge-v1.json"


def test_strict_json_parser_rejects_duplicate_keys_and_nonstandard_numbers():
    with pytest.raises(ValueError, match="Duplicate JSON object key"):
        _strict_json_loads('{"role":"PREPARER","role":"INDEPENDENT_REVIEWER"}')
    with pytest.raises(ValueError, match="Non-standard JSON number: NaN"):
        _strict_json_loads('{"exposure":NaN}')
    with pytest.raises(ValueError, match="Non-standard JSON number: Infinity"):
        _strict_json_loads('{"exposure":Infinity}')


def _challenge():
    return json.loads(CHALLENGE.read_text(encoding="utf-8"))


def _response(path, *, role, respondent, calls, locked_at, challenge_path=CHALLENGE):
    challenge_bytes = challenge_path.read_bytes()
    challenge = json.loads(challenge_bytes.decode("utf-8"))
    racks = []
    for requested in challenge["draw_request"]["racks"]:
        source_indices = [
            index
            for index, source in enumerate(challenge["sources"])
            if (source["rack"], source["order"])
            == (requested["rack"], requested["order"])
        ]
        call = calls[requested["rack"]]
        racks.append(
            {
                **requested,
                "call": call,
                "exposure_cents": requested["requested_cents"] if call == "FUND" else 0,
                "required_actions": [],
                "cited_source_indices": source_indices[:1],
                "rationale": f"Synthetic {role.lower()} rationale for {requested['rack']}.",
            }
        )
    payload = {
        "format": "computecredit-blind-draw-response/1",
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "challenge_sha256": hashlib.sha256(challenge_bytes).hexdigest(),
        "respondent_reference": respondent,
        "respondent_role": role,
        "locked_at": locked_at.isoformat(),
        "policy": challenge["draw_request"]["policy"],
        "racks": racks,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def _exchange(tmp_path):
    now = datetime.now(timezone.utc)
    preparer = tmp_path / "preparer-response.json"
    reviewer = tmp_path / "reviewer-response.json"
    answer_key = tmp_path / "answer-key.json"
    report = tmp_path / "comparison.json"
    _response(
        preparer,
        role="PREPARER",
        respondent="synthetic-preparer-01",
        calls={"C-01": "FUND", "C-02": "HOLD"},
        locked_at=now - timedelta(seconds=2),
    )
    prepared = prepare(CHALLENGE, preparer, answer_key)
    _response(
        reviewer,
        role="INDEPENDENT_REVIEWER",
        respondent="synthetic-reviewer-02",
        calls={"C-01": "HOLD", "C-02": "HOLD"},
        locked_at=datetime.now(timezone.utc),
    )
    return {
        "preparer": preparer,
        "reviewer": reviewer,
        "answer_key": answer_key,
        "report": report,
        "answer_key_sha256": prepared["answer_key_sha256"],
        "prepared": prepared,
    }


def test_challenge_validator_rejects_outcome_fields_and_non_synthetic_sources(tmp_path):
    payload = _challenge()
    payload["draw_request"]["racks"][0]["call"] = "FUND"
    with_outcome = tmp_path / "challenge-with-outcome.json"
    with_outcome.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        validate_challenge(with_outcome)

    payload = _challenge()
    payload["sources"][0]["synthetic"] = False
    non_synthetic = tmp_path / "non-synthetic-challenge.json"
    non_synthetic.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="explicitly synthetic"):
        validate_challenge(non_synthetic)


def test_response_signature_binds_decision_role_and_pinned_reference(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption, PublicFormat

    unsigned = tmp_path / "unsigned.json"
    _response(
        unsigned,
        role="INDEPENDENT_REVIEWER",
        respondent="reviewer-key-02",
        calls={"C-01": "FUND", "C-02": "HOLD"},
        locked_at=datetime.now(timezone.utc),
    )
    key = Ed25519PrivateKey.generate()
    private_path = tmp_path / "reviewer.key"
    private_path.write_text(
        key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()).hex(),
        encoding="ascii",
    )
    signed_path = tmp_path / "signed.json"
    signed = sign_response(unsigned, private_path, signed_path)
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    preparer_key = Ed25519PrivateKey.generate()
    preparer_public = preparer_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    bundle = {
        "format": "computecredit-blind-draw-trust/1",
        "keys": [
            {
                "respondent_role": "PREPARER",
                "respondent_reference": "preparer-key-01",
                "key_id": hashlib.sha256(bytes.fromhex(preparer_public)).hexdigest()[:16],
                "public_key_hex": preparer_public,
                "status": "active",
            },
            {
                "respondent_role": "INDEPENDENT_REVIEWER",
                "respondent_reference": "reviewer-key-02",
                "key_id": signed["attestation_key_id"],
                "public_key_hex": public,
                "status": "active",
            },
        ],
    }
    response = DrawResponse.model_validate(json.loads(signed_path.read_text(encoding="utf-8")))
    assert verify_response_signature(response, bundle)["verified"] is True

    altered = json.loads(signed_path.read_text(encoding="utf-8"))
    altered["racks"][0]["rationale"] = "Changed after signing"
    with pytest.raises(ValueError, match="Invalid Ed25519 response attestation"):
        verify_response_signature(DrawResponse.model_validate(altered), bundle)

    wrong_reference = dict(bundle)
    wrong_reference["keys"] = [dict(item) for item in bundle["keys"]]
    wrong_reference["keys"][1]["respondent_reference"] = "other-reviewer"
    with pytest.raises(ValueError, match="does not match its pinned trust entry"):
        verify_response_signature(response, wrong_reference)


def test_signed_responses_flow_through_pinned_prepare_and_compare(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption, PublicFormat

    now = datetime.now(timezone.utc)
    entries = []
    paths = {}
    for role, reference in (
        ("PREPARER", "preparer-key-01"),
        ("INDEPENDENT_REVIEWER", "reviewer-key-02"),
    ):
        private = Ed25519PrivateKey.generate()
        private_path = tmp_path / f"{reference}.key"
        private_path.write_text(
            private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()).hex(),
            encoding="ascii",
        )
        public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        entries.append({
            "respondent_role": role,
            "respondent_reference": reference,
            "key_id": hashlib.sha256(bytes.fromhex(public)).hexdigest()[:16],
            "public_key_hex": public,
            "status": "active",
        })
        paths[role] = (private_path, reference)

    trust_path = tmp_path / "trust.json"
    trust_path.write_text(json.dumps({"format": "computecredit-blind-draw-trust/1", "keys": entries}), encoding="utf-8")
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    signed_paths = {}
    role = "PREPARER"
    calls = {"C-01": "FUND", "C-02": "HOLD"}
    locked_at = now - timedelta(seconds=3)
    unsigned = tmp_path / f"{role}.unsigned.json"
    _response(unsigned, role=role, respondent=paths[role][1], calls=calls, locked_at=locked_at)
    signed = tmp_path / f"{role}.signed.json"
    sign_response(unsigned, paths[role][0], signed)
    signed_paths[role] = signed

    answer_key = tmp_path / "answer-key.json"
    prepared = prepare(
        CHALLENGE, signed_paths["PREPARER"], answer_key, trust_path, trust_sha
    )

    role = "INDEPENDENT_REVIEWER"
    calls = {"C-01": "HOLD", "C-02": "HOLD"}
    locked_at = datetime.now(timezone.utc)
    time.sleep(0.01)
    unsigned = tmp_path / f"{role}.unsigned.json"
    _response(unsigned, role=role, respondent=paths[role][1], calls=calls, locked_at=locked_at)
    signed = tmp_path / f"{role}.signed.json"
    sign_response(unsigned, paths[role][0], signed)
    signed_paths[role] = signed
    report = tmp_path / "report.json"
    compared = compare(
        CHALLENGE,
        answer_key,
        prepared["answer_key_sha256"],
        signed_paths["INDEPENDENT_REVIEWER"],
        report,
        trust_path,
        trust_sha,
    )
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert compared["matches"] is False
    assert payload["signatures"]["preparer"]["verified"] is True
    assert payload["signatures"]["reviewer"]["verified"] is True
    assert payload["signatures"]["identity_scope"].startswith("PINNED_KEY_REFERENCE_ONLY")
    assert {item["field"] for item in payload["differences"]} >= {"call", "rationale"}

    duplicate_response = tmp_path / "duplicate-reviewer-response.json"
    duplicate_response.write_bytes(
        signed_paths["INDEPENDENT_REVIEWER"]
        .read_bytes()
        .replace(
            b'"respondent_role": "INDEPENDENT_REVIEWER"',
            b'"respondent_role": "PREPARER",\n  "respondent_role": "INDEPENDENT_REVIEWER"',
            1,
        )
    )
    with pytest.raises(ValueError, match="Response must be valid UTF-8 JSON"):
        compare(
            CHALLENGE,
            answer_key,
            prepared["answer_key_sha256"],
            duplicate_response,
            tmp_path / "duplicate-comparison.json",
            trust_path,
            trust_sha,
        )

    dossier = tmp_path / "signed-replay.zip"
    created = create_dossier(
        CHALLENGE,
        answer_key,
        prepared["answer_key_sha256"],
        signed_paths["INDEPENDENT_REVIEWER"],
        trust_path,
        trust_sha,
        dossier,
    )
    assert stat.S_IMODE(dossier.stat().st_mode) == 0o600
    assert created["institutional_evidence"] is False
    verified_dossier = verify_dossier(dossier, trust_sha)
    assert verified_dossier["verified"] is True
    assert verified_dossier["reviewer_independence"] == "NOT_ESTABLISHED"

    duplicate_manifest_dossier = tmp_path / "duplicate-manifest-replay.zip"
    with ZipFile(dossier, "r") as source, ZipFile(
        duplicate_manifest_dossier, "w", compression=ZIP_DEFLATED
    ) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename == "manifest.json":
                marker = b'"format": "computecredit-blind-draw-replay-dossier/1",'
                content = content.replace(
                    marker,
                    marker + b'\n  "format": "computecredit-blind-draw-replay-dossier/1",',
                    1,
                )
            target.writestr(item.filename, content)
    with pytest.raises(ValueError, match="manifest is not valid UTF-8 JSON"):
        verify_dossier(duplicate_manifest_dossier, trust_sha)

    legacy_dossier = tmp_path / "legacy-replay.zip"
    with ZipFile(dossier, "r") as source, ZipFile(
        legacy_dossier, "w", compression=ZIP_DEFLATED
    ) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename == "manifest.json":
                manifest = json.loads(content.decode("utf-8"))
                manifest.pop("facility_reference", None)
                content = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8") + b"\n"
            target.writestr(item.filename, content)
    assert verify_dossier(legacy_dossier, trust_sha)["verified"] is True

    verify_process = subprocess.run(
        [
            sys.executable,
            "-m",
            "packages.reviewer.blind_draw_dossier",
            "verify",
            str(dossier),
            "--trust-bundle-sha256",
            trust_sha,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert verify_process.returncode == 0, verify_process.stderr
    assert json.loads(verify_process.stdout)["verified"] is True

    altered_dossier = tmp_path / "altered-replay.zip"
    with ZipFile(dossier, "r") as source, ZipFile(
        altered_dossier, "w", compression=ZIP_DEFLATED
    ) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename == "comparison.json":
                content += b" "
            target.writestr(item.filename, content)
    with pytest.raises(ValueError, match="component digest mismatch"):
        verify_dossier(altered_dossier, trust_sha)

    modified = json.loads(signed_paths["INDEPENDENT_REVIEWER"].read_text(encoding="utf-8"))
    modified["racks"][0]["rationale"] = "A substituted rationale"
    signed_paths["INDEPENDENT_REVIEWER"].write_text(json.dumps(modified), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid Ed25519 response attestation"):
        compare(
            CHALLENGE,
            answer_key,
            prepared["answer_key_sha256"],
            signed_paths["INDEPENDENT_REVIEWER"],
            tmp_path / "tampered-report.json",
            trust_path,
            trust_sha,
        )


def test_cli_builds_role_keys_and_signs_a_response(tmp_path):
    generated = {}
    for role, reference in (
        ("PREPARER", "cli-preparer"),
        ("INDEPENDENT_REVIEWER", "cli-reviewer"),
    ):
        private_path = tmp_path / f"{reference}.key"
        public_path = tmp_path / f"{reference}.json"
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "packages.reviewer.blind_draw_review",
                "keygen",
                "--role",
                role,
                "--respondent-reference",
                reference,
                "--private-key",
                str(private_path),
                "--public-entry",
                str(public_path),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert stat.S_IMODE(private_path.stat().st_mode) == 0o600
        generated[role] = (private_path, public_path)

    bundle_path = tmp_path / "trust.json"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "packages.reviewer.blind_draw_review",
            "trust-bundle",
            "--preparer-public",
            str(generated["PREPARER"][1]),
            "--reviewer-public",
            str(generated["INDEPENDENT_REVIEWER"][1]),
            "--output",
            str(bundle_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    trust_sha = json.loads(result.stdout)["trust_bundle_sha256"]
    trust_bundle, _ = load_pinned_trust_bundle(bundle_path, trust_sha)

    unsigned = tmp_path / "reviewer.json"
    _response(
        unsigned,
        role="INDEPENDENT_REVIEWER",
        respondent="cli-reviewer",
        calls={"C-01": "HOLD", "C-02": "HOLD"},
        locked_at=datetime.now(timezone.utc),
    )
    signed = tmp_path / "reviewer-signed.json"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "packages.reviewer.blind_draw_review",
            "sign",
            str(unsigned),
            "--private-key",
            str(generated["INDEPENDENT_REVIEWER"][0]),
            "--output",
            str(signed),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    response = DrawResponse.model_validate(json.loads(signed.read_text(encoding="utf-8")))
    assert verify_response_signature(response, trust_bundle)["role"] == "INDEPENDENT_REVIEWER"


def test_cli_runs_a_portable_blinded_exchange_and_keeps_outputs_private(tmp_path):
    challenge = _challenge()
    assert challenge["evidence_classification"] == "SYNTHETIC_SCENARIO"
    assert all("call" not in rack for rack in challenge["draw_request"]["racks"])
    assert all("requested_cents" in rack for rack in challenge["draw_request"]["racks"])

    preparer = tmp_path / "preparer-response.json"
    _response(
        preparer,
        role="PREPARER",
        respondent="synthetic-preparer-01",
        calls={"C-01": "FUND", "C-02": "HOLD"},
        locked_at=datetime.now(timezone.utc) - timedelta(seconds=2),
    )
    answer_key = tmp_path / "answer-key.json"
    prepared_process = subprocess.run(
        [
            sys.executable,
            "-m",
            "packages.reviewer.blind_draw_review",
            "prepare",
            str(CHALLENGE),
            "--preparer-response",
            str(preparer),
            "--answer-key",
            str(answer_key),
            "--allow-unsigned-synthetic",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert prepared_process.returncode == 0, prepared_process.stderr
    prepared = json.loads(prepared_process.stdout)
    assert prepared["evidence_classification"] == "SYNTHETIC_SCENARIO"
    assert prepared["institutional_evidence"] is False
    assert "preparer_response" not in prepared
    assert stat.S_IMODE(answer_key.stat().st_mode) == 0o600

    reviewer = tmp_path / "reviewer-response.json"
    _response(
        reviewer,
        role="INDEPENDENT_REVIEWER",
        respondent="synthetic-reviewer-02",
        calls={"C-01": "HOLD", "C-02": "HOLD"},
        locked_at=datetime.now(timezone.utc),
    )
    report = tmp_path / "comparison.json"
    compared_process = subprocess.run(
        [
            sys.executable,
            "-m",
            "packages.reviewer.blind_draw_review",
            "compare",
            str(CHALLENGE),
            "--answer-key",
            str(answer_key),
            "--answer-key-sha256",
            prepared["answer_key_sha256"],
            "--reviewer-response",
            str(reviewer),
            "--report",
            str(report),
            "--allow-unsigned-synthetic",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert compared_process.returncode == 0, compared_process.stderr
    result = json.loads(compared_process.stdout)
    stored_report = json.loads(report.read_text(encoding="utf-8"))
    assert result["matches"] is False
    assert result["difference_count"] == 4
    assert stored_report["evidence_classification"] == "SYNTHETIC_SCENARIO"
    assert {tuple(sorted(item.items())) for item in stored_report["differences"]} == {
        tuple(sorted({"rack": "C-01", "field": "call"}.items())),
        tuple(sorted({"rack": "C-01", "field": "exposure_cents"}.items())),
        tuple(sorted({"rack": "C-01", "field": "rationale"}.items())),
        tuple(sorted({"rack": "C-02", "field": "rationale"}.items())),
    }
    assert stored_report["reviewer_fund_cents"] == 0
    assert stat.S_IMODE(report.stat().st_mode) == 0o600


def test_compare_rejects_challenge_substitution_and_answer_key_tampering(tmp_path):
    exchange = _exchange(tmp_path)
    altered_challenge = tmp_path / "altered-challenge.json"
    altered_challenge.write_bytes(CHALLENGE.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="different challenge"):
        compare(
            altered_challenge,
            exchange["answer_key"],
            exchange["answer_key_sha256"],
            exchange["reviewer"],
            exchange["report"],
        )

    exchange["answer_key"].write_text(
        exchange["answer_key"].read_text(encoding="utf-8") + " ",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="digest differs"):
        compare(
            CHALLENGE,
            exchange["answer_key"],
            exchange["answer_key_sha256"],
            exchange["reviewer"],
            exchange["report"],
        )

    integrity_dir = tmp_path / "answer-key-integrity"
    integrity_dir.mkdir()
    exchange = _exchange(integrity_dir)
    key = json.loads(exchange["answer_key"].read_text(encoding="utf-8"))
    key["preparer_response"]["racks"][0]["rationale"] = "Tampered response"
    exchange["answer_key"].write_text(json.dumps(key), encoding="utf-8")
    refreshed_digest = hashlib.sha256(exchange["answer_key"].read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="Preparer response digest does not match"):
        compare(
            CHALLENGE,
            exchange["answer_key"],
            refreshed_digest,
            exchange["reviewer"],
            exchange["report"],
        )


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("amount", "Requested amount changed"),
        ("out_of_bounds", "Source index is out of bounds"),
        ("other_rack", "Citation belongs to a different rack"),
    ],
)
def test_compare_rejects_unsafe_permissions_and_malformed_reviewer_inputs(
    tmp_path, mutation, message
):
    exchange = _exchange(tmp_path)
    exchange["answer_key"].chmod(0o644)
    with pytest.raises(ValueError, match="group or other"):
        compare(
            CHALLENGE,
            exchange["answer_key"],
            exchange["answer_key_sha256"],
            exchange["reviewer"],
            exchange["report"],
        )

    scope_dir = tmp_path / "scope"
    scope_dir.mkdir()
    exchange = _exchange(scope_dir)
    reviewer = json.loads(exchange["reviewer"].read_text(encoding="utf-8"))
    if mutation == "amount":
        reviewer["racks"][0]["requested_cents"] += 1
    elif mutation == "out_of_bounds":
        reviewer["racks"][0]["cited_source_indices"] = [
            len(_challenge()["sources"])
        ]
    else:
        reviewer["racks"][0]["cited_source_indices"] = [
            index
            for index, source in enumerate(_challenge()["sources"])
            if source["rack"] == "C-02"
        ][:1]
    exchange["reviewer"].write_text(json.dumps(reviewer), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        compare(
            CHALLENGE,
            exchange["answer_key"],
            exchange["answer_key_sha256"],
            exchange["reviewer"],
            exchange["report"],
        )


def test_prepare_and_compare_enforce_roles_timestamps_and_unique_outputs(tmp_path):
    preparer = tmp_path / "preparer-response.json"
    answer_key = tmp_path / "answer-key.json"
    future = datetime.now(timezone.utc) + timedelta(minutes=1)
    _response(
        preparer,
        role="PREPARER",
        respondent="synthetic-preparer-01",
        calls={"C-01": "FUND", "C-02": "HOLD"},
        locked_at=future,
    )
    with pytest.raises(ValueError, match="precede answer-key creation"):
        prepare(CHALLENGE, preparer, answer_key)
    assert not answer_key.exists()

    _response(
        preparer,
        role="INDEPENDENT_REVIEWER",
        respondent="synthetic-reviewer-02",
        calls={"C-01": "FUND", "C-02": "HOLD"},
        locked_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )
    with pytest.raises(ValueError, match="PREPARER"):
        prepare(CHALLENGE, preparer, answer_key)
    assert not answer_key.exists()

    valid_dir = tmp_path / "valid"
    valid_dir.mkdir()
    exchange = _exchange(valid_dir)
    reviewer = json.loads(exchange["reviewer"].read_text(encoding="utf-8"))
    preparer = json.loads(exchange["preparer"].read_text(encoding="utf-8"))
    reviewer["respondent_reference"] = preparer["respondent_reference"]
    exchange["reviewer"].write_text(json.dumps(reviewer), encoding="utf-8")
    with pytest.raises(ValueError, match="references must differ"):
        compare(
            CHALLENGE,
            exchange["answer_key"],
            exchange["answer_key_sha256"],
            exchange["reviewer"],
            exchange["report"],
        )

    reviewer["respondent_reference"] = "synthetic-reviewer-02"
    key = json.loads(exchange["answer_key"].read_text(encoding="utf-8"))
    reviewer["locked_at"] = (
        datetime.fromisoformat(key["prepared_at"]) - timedelta(seconds=1)
    ).isoformat()
    exchange["reviewer"].write_text(json.dumps(reviewer), encoding="utf-8")
    with pytest.raises(ValueError, match="must be locked after"):
        compare(
            CHALLENGE,
            exchange["answer_key"],
            exchange["answer_key_sha256"],
            exchange["reviewer"],
            exchange["report"],
        )

    with pytest.raises(FileExistsError):
        prepare(CHALLENGE, exchange["preparer"], exchange["answer_key"])
