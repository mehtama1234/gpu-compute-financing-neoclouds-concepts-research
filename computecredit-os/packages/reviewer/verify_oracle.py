"""Offline cryptographic verifier for sealed computecredit-oracle-index/1 settlement bundles."""

from hashlib import sha256
import re

from apps.api.draws import canonical
from apps.api.security.attestation import verify_attestation

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _validate_recovery_provenance(tick: dict, idx: int) -> None:
    if not any(
        key in tick
        for key in ("synthetic", "source_observation_ids", "source_reviews")
    ):
        return
    observations = tick.get("source_observation_ids")
    reviews = tick.get("source_reviews")
    if (
        not isinstance(observations, list)
        or not observations
        or any(not isinstance(item, str) or not item for item in observations)
        or len(set(observations)) != len(observations)
        or not isinstance(tick.get("synthetic"), bool)
    ):
        raise ValueError(f"Oracle tick {idx} has invalid recovery observation references")
    if tick["synthetic"]:
        if reviews != []:
            raise ValueError(f"Oracle tick {idx} synthetic recovery print contains review evidence")
        return
    if not isinstance(reviews, list):
        raise ValueError(f"Oracle tick {idx} is missing recovery review provenance")

    by_observation = {observation_id: [] for observation_id in observations}
    review_ids = set()
    for review in reviews:
        if not isinstance(review, dict):
            raise ValueError(f"Oracle tick {idx} has invalid recovery review provenance")
        observation_id = review.get("observation_id")
        if not isinstance(observation_id, str):
            raise ValueError(f"Oracle tick {idx} has a review for an unknown observation")
        if observation_id not in by_observation:
            raise ValueError(f"Oracle tick {idx} has a review for an unknown observation")
        review_id = review.get("review_id")
        reviewer = review.get("reviewer")
        digest = review.get("observation_sha256")
        if (
            not isinstance(review_id, str)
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
            raise ValueError(f"Oracle tick {idx} has invalid recovery review provenance")
        review_ids.add(review_id)
        by_observation[observation_id].append((reviewer, digest))

    for observation_id, observation_reviews in by_observation.items():
        if (
            len(observation_reviews) != 2
            or len({reviewer for reviewer, _ in observation_reviews}) != 2
            or len({digest for _, digest in observation_reviews}) != 1
        ):
            raise ValueError(
                f"Oracle tick {idx} observation {observation_id} lacks two matching independent reviews"
            )


def verify_oracle_bundle(
    bundle: dict,
    trusted_pubkeys: set[str] | None = None,
) -> dict:
    record = bundle.get("record")
    if not isinstance(record, dict):
        raise ValueError("Missing oracle bundle record")
    if record.get("format") != "computecredit-oracle-index/1":
        raise ValueError("Unsupported oracle bundle format")

    expected = sha256(canonical(record)).hexdigest()
    if bundle.get("sha256") != expected:
        raise ValueError("Oracle bundle digest mismatch")

    ticks = record.get("ticks", [])
    if not isinstance(ticks, list):
        raise ValueError("Invalid oracle ticks list")
    if record.get("tick_count") != len(ticks):
        raise ValueError("Oracle tick count does not match the record")
    for idx, tick in enumerate(ticks):
        if not isinstance(tick, dict):
            raise ValueError(f"Invalid oracle tick {idx}")
        _validate_recovery_provenance(tick, idx)
        if not tick.get("locked"):
            raise ValueError(f"Oracle tick {idx} is not first-print locked")
        max_share = float(tick.get("max_share_pct", 100.0))
        if max_share > 10.0001:
            raise ValueError(
                f"Oracle tick {idx} violates 10% single-contributor cap ({max_share}%)"
            )
        if int(tick.get("participants", 0)) < 10:
            raise ValueError(
                f"Oracle tick {idx} violates 10-participant minimum liquidity rule"
            )

    attestation = bundle.get("attestation")
    if not isinstance(attestation, dict):
        raise ValueError("Missing Ed25519 attestation on oracle bundle")
    att_result = verify_attestation(
        expected, attestation, trusted_pubkeys=trusted_pubkeys
    )
    return {
        "family": record["family"],
        "sku": record["sku"],
        "tick_count": len(ticks),
        "sha256": expected,
        "attestation": att_result,
    }
