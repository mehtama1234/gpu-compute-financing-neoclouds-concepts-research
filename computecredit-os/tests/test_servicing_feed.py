import hashlib
import json
from pathlib import Path

import pytest

from packages.servicing.convert_feed import convert


ROOT = Path(__file__).resolve().parents[1]
FEED_PATH = ROOT / "fixtures/synthetic-minimum-servicing-feed.json"
SOURCE_PATH = ROOT / "fixtures/synthetic-servicer-source.csv"


def _convert(feed, authorization_digest=None):
    return convert(
        feed,
        source_snapshot_path=SOURCE_PATH,
        source_snapshot_sha256=hashlib.sha256(SOURCE_PATH.read_bytes()).hexdigest(),
        authorization_record_sha256=authorization_digest,
        statement_reference="TEST-STATEMENT-001",
        period_start="2026-10-01",
        period_end="2026-10-31",
        include_statuses={"posted"},
    )


def test_synthetic_feed_keeps_v1_manifest_without_authorization_digest():
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))

    _, manifest = _convert(feed)

    assert manifest["format"] == "computecredit-servicing-conversion/1"
    assert manifest["authorization_sha256"] is None


def test_partner_feed_binds_supplied_authorization_artifact_digest():
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    feed.pop("scenario_label")
    feed.update(
        format="computecredit-servicing-intake/2",
        evidence_classification="PARTNER_AUTHORIZED",
        authorization_reference="approval-record-001",
    )
    artifact = b"synthetic approval artifact; not institutional evidence\n"
    digest = hashlib.sha256(artifact).hexdigest()
    feed["authorization_sha256"] = digest

    _, manifest = _convert(feed, authorization_digest=digest)

    assert manifest["format"] == "computecredit-servicing-conversion/2"
    assert manifest["authorization_reference"] == "approval-record-001"
    assert manifest["authorization_sha256"] == digest
    assert any("does not authenticate the grantor" in item for item in manifest["limitations"])


def test_partner_feed_rejects_missing_or_mismatched_authorization_artifact():
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    feed.pop("scenario_label")
    feed.update(
        format="computecredit-servicing-intake/2",
        evidence_classification="PARTNER_AUTHORIZED",
        authorization_reference="approval-record-001",
        authorization_sha256="a" * 64,
    )

    with pytest.raises(ValueError, match="Authorization record file digest"):
        _convert(feed)
    with pytest.raises(ValueError, match="Authorization record file digest"):
        _convert(feed, authorization_digest="b" * 64)


def test_partner_feed_cannot_use_synthetic_format():
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    feed.pop("scenario_label")
    feed.update(
        evidence_classification="PARTNER_AUTHORIZED",
        authorization_reference="approval-record-001",
        authorization_sha256="a" * 64,
    )

    with pytest.raises(ValueError, match="Partner feeds must use"):
        _convert(feed)
