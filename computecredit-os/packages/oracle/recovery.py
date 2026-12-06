"""Canonical recovery observation packets shared by API and offline tooling."""

from hashlib import sha256
import json
import math
import re


_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def observation_packet(observation):
    if isinstance(observation, dict):
        return observation
    return {
        "id": observation.id,
        "disposition_id": observation.disposition_id,
        "sku": observation.sku,
        "sale_day": observation.sale_day.isoformat(),
        "serials": observation.data["serials"],
        "quantity": observation.quantity,
        "proceeds_cents": observation.proceeds_cents,
        "participant": observation.participant,
        "data": observation.data,
        "synthetic": observation.synthetic,
    }


def observation_packet_sha256(observation):
    return sha256(canonical(observation_packet(observation))).hexdigest()


def recovery_review_statement(
    review_id,
    observation_id,
    reviewer,
    decision,
    evidence_reference,
    observation_sha256,
):
    """Canonical fields covered by a reviewer signature in an offline witness."""
    return {
        "format": "computecredit-recovery-observation-review/1",
        "review_id": review_id,
        "observation_id": observation_id,
        "reviewer": reviewer,
        "decision": decision,
        "evidence_reference": evidence_reference,
        "observation_sha256": observation_sha256,
    }


def recovery_review_statement_sha256(**fields):
    return sha256(canonical(recovery_review_statement(**fields))).hexdigest()


def reconciliation_packet(observations, dispositions):
    return {
        "format": "computecredit-recovery-reconciliation/1",
        "dispositions": sorted(dispositions, key=lambda item: item["id"]),
        "observations": sorted(
            [observation_packet(item) for item in observations],
            key=lambda item: item["id"],
        ),
    }


def reconciliation_sha256(packet):
    return sha256(canonical(packet)).hexdigest()


def has_permissioned_review_provenance(tick):
    """Check the public claim shape for a permissioned, independently reviewed print.

    This validates linked metadata only. It does not authenticate reviewers, legal
    authority, permission artifacts, or source sale records.
    """
    if not isinstance(tick, dict):
        return False
    observations = tick.get("source_observation_ids")
    reviews = tick.get("source_reviews")
    value = tick.get("value")
    volume = tick.get("volume")
    participants = tick.get("participants")
    max_share = tick.get("max_share_pct")
    if (
        tick.get("synthetic") is not False
        or tick.get("locked") is not True
        or tick.get("permission_status") != "REVIEWED_PERMISSION_CLAIM"
        or tick.get("credit_decision_use_status") != "DECLARED_FOR_ALL_SOURCES"
        or tick.get("anonymize_use_status") != "DECLARED_FOR_ALL_SOURCES"
        or tick.get("permission_attestation_status") != "VERIFIED_FOR_ALL_SOURCES"
        or not isinstance(tick.get("manifest"), str)
        or not _SHA256.fullmatch(tick["manifest"])
        or not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value <= 0
        or not isinstance(volume, (int, float))
        or isinstance(volume, bool)
        or not math.isfinite(volume)
        or volume < 100
        or not isinstance(participants, int)
        or isinstance(participants, bool)
        or participants < 10
        or not isinstance(max_share, (int, float))
        or isinstance(max_share, bool)
        or not math.isfinite(max_share)
        or max_share <= 0
        or max_share > 10.0001
        or not isinstance(tick.get("source_reconciliation_sha256"), str)
        or not _SHA256.fullmatch(tick["source_reconciliation_sha256"])
        or not isinstance(observations, list)
        or not observations
        or any(not isinstance(item, str) or not item for item in observations)
        or len(set(observations)) != len(observations)
        or not isinstance(reviews, list)
        or len(reviews) != 2 * len(observations)
    ):
        return False
    grouped = {observation_id: [] for observation_id in observations}
    review_ids = set()
    for review in reviews:
        if not isinstance(review, dict):
            return False
        observation_id = review.get("observation_id")
        review_id = review.get("review_id")
        reviewer = review.get("reviewer")
        digest = review.get("observation_sha256")
        if (
            not isinstance(observation_id, str)
            or observation_id not in grouped
            or not isinstance(review_id, str)
            or not review_id
            or review_id in review_ids
            or not isinstance(reviewer, str)
            or not reviewer
            or review.get("decision") != "accept"
            or not isinstance(review.get("evidence_reference"), str)
            or not review["evidence_reference"]
            or not isinstance(digest, str)
            or not _SHA256.fullmatch(digest)
        ):
            return False
        review_ids.add(review_id)
        grouped[observation_id].append((reviewer, digest))
    return all(
        len(items) == 2
        and len({reviewer for reviewer, _ in items}) == 2
        and len({digest for _, digest in items}) == 1
        for items in grouped.values()
    )
