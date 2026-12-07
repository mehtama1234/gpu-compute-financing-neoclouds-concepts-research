from datetime import datetime, timezone

from packages.draw_policy.telemetry_freshness import assess_telemetry_freshness


def test_telemetry_freshness_distinguishes_missing_stale_and_future():
    assessed_at = datetime(2026, 12, 6, 12, tzinfo=timezone.utc).isoformat()
    assert assess_telemetry_freshness(None, assessed_at, 3600)["status"] == "MISSING"
    stale = (datetime(2026, 12, 6, 10, tzinfo=timezone.utc)).isoformat()
    assert assess_telemetry_freshness(stale, assessed_at, 3600)["status"] == "STALE"
    recent = (datetime(2026, 12, 6, 11, 30, tzinfo=timezone.utc)).isoformat()
    assert assess_telemetry_freshness(recent, assessed_at, 3600)["status"] == "FRESH"
    future = (datetime(2026, 12, 6, 12, 10, tzinfo=timezone.utc)).isoformat()
    assert assess_telemetry_freshness(future, assessed_at, 3600)["status"] == "FUTURE"


def test_telemetry_freshness_rejects_naive_timestamps_and_invalid_policy():
    assessed_at = datetime(2026, 12, 6, 12, tzinfo=timezone.utc).isoformat()
    naive = (datetime(2026, 12, 6, 11, 30)).isoformat()
    assert assess_telemetry_freshness(naive, assessed_at, 3600)["status"] == "TIMESTAMP_INVALID"
    aware = (datetime(2026, 12, 6, 11, 30, tzinfo=timezone.utc)).isoformat()
    assert assess_telemetry_freshness(aware, assessed_at, None)["status"] == "POLICY_INVALID"
