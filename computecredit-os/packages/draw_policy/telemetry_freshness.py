"""Deterministic freshness checks for source-declared telemetry timestamps."""

from math import ceil
from datetime import datetime, timezone


def assess_telemetry_freshness(
    observed_at: str | None,
    assessed_at: str,
    max_age_seconds: int | None,
) -> dict:
    """Classify timestamp freshness without treating timestamps as source proof."""
    result = {
        "observed_at": observed_at,
        "assessed_at": assessed_at,
        "max_age_seconds": max_age_seconds,
        "age_seconds": None,
    }
    if type(max_age_seconds) is not int or max_age_seconds < 1:
        return {**result, "status": "POLICY_INVALID"}
    if observed_at is None:
        return {**result, "status": "MISSING"}
    try:
        observed = datetime.fromisoformat(observed_at)
        assessed = datetime.fromisoformat(assessed_at)
    except (TypeError, ValueError):
        return {**result, "status": "TIMESTAMP_INVALID"}
    if observed.tzinfo is None or observed.utcoffset() is None:
        return {**result, "status": "TIMESTAMP_INVALID"}
    if assessed.tzinfo is None or assessed.utcoffset() is None:
        return {**result, "status": "TIMESTAMP_INVALID"}
    age_delta = (
        assessed.astimezone(timezone.utc) - observed.astimezone(timezone.utc)
    ).total_seconds()
    result["age_seconds"] = ceil(max(0, age_delta))
    if age_delta < -300:
        return {**result, "status": "FUTURE"}
    if age_delta < 0:
        return {**result, "status": "FRESH"}
    return {
        **result,
        "status": "FRESH" if age_delta <= max_age_seconds else "STALE",
    }
