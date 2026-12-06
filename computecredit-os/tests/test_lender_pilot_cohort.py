from pathlib import Path

import pytest

from packages.reviewer.lender_pilot_cohort import (
    summarize_cohort,
    verify_report_integrity,
)
from packages.reviewer.lender_pilot_measurement import PilotMeasurement

FIXTURES = Path(__file__).parent.parent / "fixtures"


def studies():
    return [
        PilotMeasurement.model_validate_json(
            (FIXTURES / filename).read_text(encoding="utf-8")
        )
        for filename in (
            "synthetic-lender-pilot-measurement.json",
            "synthetic-lender-pilot-measurement-02.json",
        )
    ]


def test_cohort_requires_two_institutions_and_pools_all_reviews():
    first, second = studies()
    report = summarize_cohort([first, second])
    assert report["institution_count"] == 2
    assert report["review_count"] == 6
    assert report["incomplete_review_count"] == 2
    assert report["reproduced_before_deadline_count"] == 2
    assert report["reproducibility_rate"] == pytest.approx(1 / 3)
    assert report["institutional_acceptance"] is False
    assert report["classification"] == "SYNTHETIC_SCENARIO"
    for institution_ref in ("institution:synthetic-01", "institution:synthetic-02"):
        coverage = report["scenario_replay_coverage_by_institution"][institution_ref]
        assert coverage["clean_draw"]["all_reviews_reproduced_before_deadline"] is True
        assert coverage["delay"]["all_reviews_attempted"] is False
        assert coverage["waiver"]["all_reviews_attempted"] is True
        assert coverage["waiver"]["all_reviews_reproduced_before_deadline"] is False
    assert report["cohort_scenario_replay_coverage"]["clean_draw"][
        "all_institutions_reproduced_every_review"
    ] is True
    assert report["cohort_scenario_replay_coverage"]["delay"][
        "institutions_with_attempted_replay_count"
    ] == 0
    assert report["cohort_scenario_replay_coverage"]["waiver"][
        "institutions_with_reproduced_replay_count"
    ] == 0
    elapsed = report["pooled_metric_summaries"]["elapsed_review_seconds"]
    assert elapsed == {
        "baseline": {"observed_count": 6, "median": 10800},
        "pilot": {"observed_count": 6, "median": 9000},
        "paired_pilot_minus_baseline": {"observed_count": 6, "median": -1800},
    }


def test_cohort_rejects_single_or_duplicate_institution_studies():
    first, second = studies()
    with pytest.raises(ValueError, match="at least two institution studies"):
        summarize_cohort([first])
    with pytest.raises(ValueError, match="distinct institution"):
        summarize_cohort([first, first])
    duplicate_ref = second.model_copy(update={"study_ref": first.study_ref})
    with pytest.raises(ValueError, match="study references must be unique"):
        summarize_cohort([first, duplicate_ref])


def test_cohort_keeps_synthetic_and_authorized_records_separate():
    first, second = studies()
    authorized = second.model_copy(update={"classification": "AUTHORIZED_INSTITUTIONAL_RECORDS"})
    with pytest.raises(ValueError, match="cannot be mixed"):
        summarize_cohort([first, authorized])


def test_cohort_report_is_deterministic_and_binds_exact_source_packets():
    first, second = studies()
    report = summarize_cohort([first, second])
    reversed_report = summarize_cohort([second, first])
    assert report == reversed_report
    assert report["format"] == "computecredit-lender-pilot-cohort/2"
    assert report["latest_study_capture_on"] == max(
        first.captured_on, second.captured_on
    ).isoformat()
    assert [entry["institution_ref"] for entry in report["source_studies"]] == [
        "institution:synthetic-01",
        "institution:synthetic-02",
    ]
    assert all(len(entry["packet_sha256"]) == 64 for entry in report["source_studies"])
    assert verify_report_integrity(report)

    tampered = {**report, "review_count": report["review_count"] + 1}
    with pytest.raises(ValueError, match="report digest differs"):
        verify_report_integrity(tampered)


def test_cohort_requires_a_digest_for_each_source_packet():
    first, second = studies()
    with pytest.raises(ValueError, match="exactly one source packet digest"):
        summarize_cohort([first, second], {first.study_ref: "a" * 64})
    with pytest.raises(ValueError, match="lowercase SHA-256"):
        summarize_cohort(
            [first, second],
            {first.study_ref: "A" * 64, second.study_ref: "b" * 64},
        )
