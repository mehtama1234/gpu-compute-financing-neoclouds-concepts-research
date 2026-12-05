from pathlib import Path

import pytest

from packages.reviewer.lender_pilot_cohort import summarize_cohort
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
