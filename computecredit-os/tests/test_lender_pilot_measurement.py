import pytest
from pydantic import ValidationError

from packages.reviewer.lender_pilot_measurement import PilotMeasurement, summarize

DIGEST = "a" * 64


def reference(value):
    return {"reference": value, "sha256": DIGEST}


def packet():
    reviews = []
    for index, kind in enumerate(("clean_draw", "delay", "waiver")):
        reviews.append(
            {
                "review_ref": f"review:{index + 1}",
                "review_type": kind,
                "completeness": "incomplete" if index == 1 else "complete",
                "baseline": {
                    "elapsed_review_seconds": 600 + index * 100,
                    "analyst_seconds": 1800,
                    "false_holds": 0,
                    "missed_exceptions": 1 if index == 2 else 0,
                    "reviewer_citation_gaps": 1,
                    "funding_condition_changes": 1,
                    "borrower_evidence_requests": 2,
                    "borrower_resubmissions": 1,
                    "borrower_evidence_seconds": 300,
                },
                "pilot": {
                    "elapsed_review_seconds": 400 + index * 100,
                    "analyst_seconds": 1200,
                    "false_holds": 0,
                    "missed_exceptions": 0,
                    "reviewer_citation_gaps": 0,
                    "funding_condition_changes": 1,
                    "borrower_evidence_requests": 1,
                    "borrower_resubmissions": 0,
                    "borrower_evidence_seconds": 200,
                },
                "draw_packet": reference(f"ref:synthetic-draw-{index + 1}"),
                "baseline_source": reference(f"ref:synthetic-baseline-{index + 1}"),
                "pilot_source": reference(f"ref:synthetic-pilot-{index + 1}"),
                "independent_replay": (
                    reference(f"ref:synthetic-replay-{index + 1}")
                    if index != 1
                    else None
                ),
                "reproduction": {
                    "attempted": index != 1,
                    "rack_calls_match": index != 2 if index != 1 else None,
                    "exposure_match": True if index != 1 else None,
                    "required_actions_match": True if index != 1 else None,
                    "source_citations_match": True if index != 1 else None,
                    "before_deadline": True if index != 1 else None,
                },
            }
        )
    return {
        "format": "computecredit-lender-pilot-measurement/1",
        "classification": "SYNTHETIC_SCENARIO",
        "study_ref": "study:synthetic-01",
        "institution_ref": "institution:synthetic-01",
        "captured_on": "2026-12-05",
        "reviews": reviews,
    }


def test_summary_includes_incomplete_reviews_and_reports_metric_coverage():
    report = summarize(PilotMeasurement.model_validate(packet()))
    assert report["review_count"] == 3
    assert report["incomplete_review_count"] == 1
    assert report["reproduced_before_deadline_count"] == 1
    assert report["reproducibility_rate"] == pytest.approx(1 / 3)
    elapsed = report["metric_summaries"]["elapsed_review_seconds"]
    assert elapsed == {
        "baseline": {"observed_count": 3, "median": 700},
        "pilot": {"observed_count": 3, "median": 500},
        "paired_pilot_minus_baseline": {"observed_count": 3, "median": -200},
    }
    assert report["institutional_acceptance"] is False
    assert report["classification"] == "SYNTHETIC_SCENARIO"
    assert report["review_artifact_links"][0]["draw_packet_sha256"] == DIGEST
    assert report["review_artifact_links"][0]["independent_replay_reference"] == "ref:synthetic-replay-1"


def test_missing_metric_is_not_counted_as_zero():
    data = packet()
    data["reviews"][1]["pilot"].pop("analyst_seconds")
    report = summarize(PilotMeasurement.model_validate(data))
    assert report["metric_summaries"]["analyst_seconds"]["pilot"] == {
        "observed_count": 2,
        "median": 1200,
    }
    assert report["metric_summaries"]["analyst_seconds"][
        "paired_pilot_minus_baseline"
    ] == {"observed_count": 2, "median": -600}
    assert report["metric_summaries"]["reviewer_citation_gaps"][
        "paired_pilot_minus_baseline"
    ] == {"observed_count": 3, "median": -1}


def test_complete_review_requires_all_measures_and_an_independent_replay():
    data = packet()
    data["reviews"][0]["pilot"].pop("analyst_seconds")
    with pytest.raises(ValidationError, match="complete reviews require baseline and pilot values"):
        PilotMeasurement.model_validate(data)

    data = packet()
    data["reviews"][0]["reproduction"] = {"attempted": False}
    data["reviews"][0]["independent_replay"] = None
    with pytest.raises(ValidationError, match="complete reviews require an attempted independent replay"):
        PilotMeasurement.model_validate(data)

    data = packet()
    data["reviews"][0]["completeness"] = "incomplete"
    data["reviews"][0]["pilot"].pop("analyst_seconds")
    data["reviews"][0]["reproduction"] = {"attempted": False}
    data["reviews"][0]["independent_replay"] = None
    PilotMeasurement.model_validate(data)


def test_authorized_study_requires_protected_authorization_reference():
    data = packet()
    data["classification"] = "AUTHORIZED_INSTITUTIONAL_RECORDS"
    with pytest.raises(ValidationError, match="structured authorization scope"):
        PilotMeasurement.model_validate(data)
    data["authorization"] = {
        "evidence": reference("protected://study/authorization"),
        "approved_on": "2026-12-01",
        "expires_on": "2027-01-31",
        "retention_until": "2027-06-30",
        "purpose": "historical_draw_delay_waiver_replay",
        "scope": [
            "decision_packet_metadata",
            "baseline_workflow_measures",
            "pilot_workflow_measures",
            "independent_replay_results",
        ],
        "processing": "institution_controlled_local",
        "owner_ref": "participant:owner-01",
        "participants": [
            {"participant_ref": "participant:owner-01", "role": "institution_owner"},
            {"participant_ref": "participant:preparer-01", "role": "preparer"},
            {
                "participant_ref": "participant:reviewer-01",
                "role": "independent_reviewer",
            },
        ],
    }
    for index, review in enumerate(data["reviews"]):
        review["draw_packet"] = reference(f"protected://draw/{index + 1}")
        review["baseline_source"] = reference(f"protected://baseline/{index + 1}")
        review["pilot_source"] = reference(f"protected://pilot/{index + 1}")
        if review["reproduction"]["attempted"]:
            review["independent_replay"] = reference(f"protected://replay/{index + 1}")
    approved = PilotMeasurement.model_validate(data)
    assert approved.classification == "AUTHORIZED_INSTITUTIONAL_RECORDS"
    report = summarize(approved)
    assert report["authorized_processing"] == "institution_controlled_local"
    assert report["authorized_participant_count"] == 3
    assert report["authorized_participant_roles"] == [
        "independent_reviewer",
        "institution_owner",
        "preparer",
    ]
    data["authorization"]["scope"] = [
        "decision_packet_metadata",
        "decision_packet_metadata",
        "pilot_workflow_measures",
        "independent_replay_results",
    ]
    with pytest.raises(ValidationError, match="authorization scope must cover"):
        PilotMeasurement.model_validate(data)
    data["authorization"]["scope"] = [
        "decision_packet_metadata",
        "baseline_workflow_measures",
        "pilot_workflow_measures",
        "independent_replay_results",
    ]
    data["authorization"]["expires_on"] = "2026-12-04"
    with pytest.raises(ValidationError, match="outside the authorization period"):
        PilotMeasurement.model_validate(data)
    data["authorization"]["expires_on"] = "2027-01-31"
    data["authorization"]["participants"] = data["authorization"]["participants"][:2]
    with pytest.raises(ValidationError, match="at least 3 items"):
        PilotMeasurement.model_validate(data)
    data["authorization"]["participants"] = [
        {"participant_ref": "participant:owner-01", "role": "institution_owner"},
        {"participant_ref": "participant:preparer-01", "role": "preparer"},
        {"participant_ref": "participant:reviewer-01", "role": "data_custodian"},
    ]
    with pytest.raises(ValidationError, match="independent reviewer roles"):
        PilotMeasurement.model_validate(data)
    data["authorization"]["participants"] = [
        {"participant_ref": "participant:owner-01", "role": "institution_owner"},
        {"participant_ref": "participant:preparer-01", "role": "preparer"},
        {
            "participant_ref": "participant:reviewer-01",
            "role": "independent_reviewer",
        },
    ]
    data["reviews"][0]["pilot_source"] = reference("ref:unprotected-pilot-source")
    with pytest.raises(ValidationError, match="authorized study sources require protected references"):
        PilotMeasurement.model_validate(data)


def test_replay_attempt_must_match_replay_artifact_presence():
    data = packet()
    data["reviews"][0]["independent_replay"] = None
    with pytest.raises(ValidationError, match="attempted reviews require a replay artifact"):
        PilotMeasurement.model_validate(data)
    data = packet()
    data["reviews"][1]["independent_replay"] = reference("ref:synthetic-unexpected-replay")
    with pytest.raises(ValidationError, match="unattempted reviews cannot cite one"):
        PilotMeasurement.model_validate(data)


def test_duplicate_reviews_and_missing_scenario_are_rejected():
    data = packet()
    data["reviews"][2]["review_ref"] = data["reviews"][0]["review_ref"]
    with pytest.raises(ValidationError, match="review references must be unique"):
        PilotMeasurement.model_validate(data)
    data = packet()
    data["reviews"][2]["review_type"] = "clean_draw"
    with pytest.raises(ValidationError, match="clean draw, delay, and waiver"):
        PilotMeasurement.model_validate(data)


def test_measure_counts_reject_boolean_values():
    data = packet()
    data["reviews"][0]["baseline"]["false_holds"] = True
    with pytest.raises(ValidationError):
        PilotMeasurement.model_validate(data)
