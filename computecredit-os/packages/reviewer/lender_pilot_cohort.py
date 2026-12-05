"""Combine at least two institution-specific lender pilot measurement packets."""

import argparse
from datetime import date
import json
from pathlib import Path
import statistics
import sys

from packages.reviewer.lender_pilot_measurement import (
    METRICS,
    PilotMeasurement,
    summarize,
)

FORMAT = "computecredit-lender-pilot-cohort/1"
REVIEW_TYPES = ("clean_draw", "delay", "waiver")


def _scenario_replay_coverage(study):
    coverage = {}
    for review_type in REVIEW_TYPES:
        reviews = [review for review in study.reviews if review.review_type == review_type]
        attempted = [review for review in reviews if review.reproduction.attempted]
        reproduced = [
            review for review in reviews if review.reproduction.reproduced_before_deadline
        ]
        coverage[review_type] = {
            "review_count": len(reviews),
            "attempted_count": len(attempted),
            "reproduced_before_deadline_count": len(reproduced),
            "all_reviews_attempted": len(attempted) == len(reviews),
            "all_reviews_reproduced_before_deadline": len(reproduced) == len(reviews),
        }
    return coverage


def summarize_cohort(studies: list[PilotMeasurement]):
    if len(studies) < 2:
        raise ValueError("a cohort requires at least two institution studies")
    institution_refs = [study.institution_ref for study in studies]
    if len(institution_refs) != len(set(institution_refs)):
        raise ValueError("each cohort study must represent a distinct institution")
    study_refs = [study.study_ref for study in studies]
    if len(study_refs) != len(set(study_refs)):
        raise ValueError("cohort study references must be unique")
    classifications = {study.classification for study in studies}
    if len(classifications) != 1:
        raise ValueError("synthetic and authorized institutional studies cannot be mixed")

    reviews = [review for study in studies for review in study.reviews]
    denominator = len(reviews)
    reproduced = sum(review.reproduction.reproduced_before_deadline for review in reviews)
    metrics = {}
    for name in METRICS:
        summary = {}
        baseline = [
            getattr(review.baseline, name)
            for review in reviews
            if getattr(review.baseline, name) is not None
        ]
        pilot = [
            getattr(review.pilot, name)
            for review in reviews
            if getattr(review.pilot, name) is not None
        ]
        paired = [
            getattr(review.pilot, name) - getattr(review.baseline, name)
            for review in reviews
            if getattr(review.pilot, name) is not None
            and getattr(review.baseline, name) is not None
        ]
        summary["baseline"] = {
            "observed_count": len(baseline),
            "median": statistics.median(baseline) if baseline else None,
        }
        summary["pilot"] = {
            "observed_count": len(pilot),
            "median": statistics.median(pilot) if pilot else None,
        }
        summary["paired_pilot_minus_baseline"] = {
            "observed_count": len(paired),
            "median": statistics.median(paired) if paired else None,
        }
        metrics[name] = summary

    institution_scenario_coverage = {
        study.institution_ref: _scenario_replay_coverage(study) for study in studies
    }
    cohort_scenario_coverage = {}
    for review_type in REVIEW_TYPES:
        institution_reports = [
            coverage[review_type]
            for coverage in institution_scenario_coverage.values()
        ]
        cohort_scenario_coverage[review_type] = {
            "institution_count": len(institution_reports),
            "institutions_with_attempted_replay_count": sum(
                report["attempted_count"] > 0 for report in institution_reports
            ),
            "institutions_with_reproduced_replay_count": sum(
                report["reproduced_before_deadline_count"] > 0
                for report in institution_reports
            ),
            "all_institutions_attempted_every_review": all(
                report["all_reviews_attempted"] for report in institution_reports
            ),
            "all_institutions_reproduced_every_review": all(
                report["all_reviews_reproduced_before_deadline"]
                for report in institution_reports
            ),
        }

    return {
        "format": FORMAT,
        "classification": next(iter(classifications)),
        "institution_count": len(studies),
        "study_count": len(studies),
        "study_refs": study_refs,
        "captured_on": date.today().isoformat(),
        "review_count": denominator,
        "incomplete_review_count": sum(
            review.completeness == "incomplete" for review in reviews
        ),
        "reproduced_before_deadline_count": reproduced,
        "reproducibility_rate": reproduced / denominator,
        "institution_reports": [summarize(study) for study in studies],
        "scenario_replay_coverage_by_institution": institution_scenario_coverage,
        "cohort_scenario_replay_coverage": cohort_scenario_coverage,
        "pooled_metric_summaries": metrics,
        "scope": "DECLARED_STUDY_PACKETS_ONLY; NO_SOURCE_AUTHENTICATION_OR_ACCEPTANCE",
        "institutional_acceptance": False,
    }


def verify(paths):
    studies = [
        PilotMeasurement.model_validate_json(Path(path).read_text(encoding="utf-8"))
        for path in paths
    ]
    return summarize_cohort(studies)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studies", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.studies), indent=2, sort_keys=True))
    except Exception as exc:
        print(f"Lender pilot cohort rejected: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
