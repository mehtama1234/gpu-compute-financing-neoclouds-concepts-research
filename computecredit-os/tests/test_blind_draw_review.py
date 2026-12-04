"""End-to-end checks for the synthetic offline blind-draw exchange."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from packages.reviewer.blind_draw_review import prepare, compare
from packages.reviewer.verify_blind_draw_challenge import validate as validate_challenge


ROOT = Path(__file__).resolve().parents[1]
CHALLENGE = ROOT / "fixtures/synthetic-blind-draw-challenge-v1.json"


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
    assert result["difference_count"] == 2
    assert stored_report["evidence_classification"] == "SYNTHETIC_SCENARIO"
    assert stored_report["differences"] == [
        {"rack": "C-01", "field": "call"},
        {"rack": "C-01", "field": "exposure_cents"},
    ]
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
