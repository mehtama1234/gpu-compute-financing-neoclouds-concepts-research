"""Canonical recovery observation packets shared by API and offline tooling."""

from hashlib import sha256
import json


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
