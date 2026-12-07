"""Independently replay a permissioned rental index print and its evidence witness."""

import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from packages.oracle.permission import (
    load_pinned_trust_bundle as load_permission_bundle,
    verify_permission_attestation,
)
from packages.oracle.permission_history import replay_permission_history
from packages.oracle.permission_revocation import revocation_applies, verify_permission_revocation
from packages.reviewer.strict_json import loads as strict_json_loads
from packages.reviewer.signing_trust import load_pinned_bundle, trust_for_attestation
from apps.api.security.attestation import verify_attestation
from apps.api.draws import canonical
from apps.api.oracle import Trade, Window


def _read(path):
    try:
        result = strict_json_loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read valid JSON from {path}") from exc
    if not isinstance(result, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return result


def _digest(value):
    return sha256(canonical(value)).hexdigest()


def _verify_review(review, observation, trusted_keys):
    fields = review.get("data")
    if not isinstance(fields, dict):
        raise ValueError("Review statement is missing")
    expected = {
        "format": "computecredit-rental-observation-review/1",
        "review_id": review.get("id"),
        "observation_id": observation["id"],
        "reviewer": review.get("reviewer"),
        "decision": review.get("decision"),
        "evidence_reference": fields.get("evidence_reference"),
        "observation_sha256": _digest(observation),
    }
    if any(fields.get(key) != value for key, value in expected.items() if key != "format"):
        raise ValueError("Review does not bind the exact rental observation")
    statement_digest = _digest(expected)
    if fields.get("statement_sha256") != statement_digest:
        raise ValueError("Review statement digest differs")
    attestation = fields.get("attestation")
    if (
        not isinstance(review.get("reviewer"), str)
        or not review["reviewer"]
        or not fields.get("evidence_reference")
        or fields.get("decision") != "accept"
        or (
            observation.get("data", {}).get("recorded_by")
            and observation["data"]["recorded_by"] == review["reviewer"]
        )
        or not isinstance(attestation, dict)
        or attestation.get("signer_subject_hash")
        != sha256(review["reviewer"].encode("utf-8")).hexdigest()
    ):
        raise ValueError("Rental reviewer identity, decision, or independence binding is invalid")
    trust_for_attestation(attestation, trusted_keys)
    if attestation.get("signer_role") != "credit_officer":
        raise ValueError("Review attestation is not signed by a credit officer key")
    verify_attestation(statement_digest, attestation, trust_bundle=trusted_keys)
    return statement_digest


def verify_rental_oracle_witness(
    bundle, witness, *, trust_bundle, permission_trust_bundle,
    permission_trust_bundle_sha256,
    permission_artifacts=None, evidence_artifacts=None,
    allow_missing_artifacts=False,
    permission_history=False,
    permission_evaluated_on=None,
    permission_revocations=None,
):
    record = bundle.get("record")
    if not isinstance(record, dict) or record.get("format") != "computecredit-oracle-index/1":
        raise ValueError("Unsupported signed oracle index format")
    expected_bundle_digest = _digest(record)
    if bundle.get("sha256") != expected_bundle_digest:
        raise ValueError("Signed index record digest differs")
    trust_for_attestation(bundle.get("attestation"), trust_bundle)
    verify_attestation(expected_bundle_digest, bundle["attestation"], trust_bundle=trust_bundle)
    if record.get("family") != "rental_dscr" or witness.get("family") != "rental_dscr":
        raise ValueError("Rental witness family differs from signed index")
    if witness.get("sku") != record.get("sku") or witness.get("format") != "computecredit-rental-oracle-witness/1":
        raise ValueError("Rental witness does not match the signed index")
    if witness.get("source_observation_ids") != sorted(set(witness.get("source_observation_ids", []))):
        raise ValueError("Witness observation IDs must be unique and sorted")
    tick = witness.get("tick")
    day = witness.get("day")
    if not isinstance(tick, dict) or tick.get("day") != day:
        raise ValueError("Witness tick does not match its day")
    if tick.get("locked") is not True or tick.get("window_days") != 3:
        raise ValueError("Rental print is not a locked three-day window")
    matching = [item for item in record.get("ticks", []) if item.get("day") == day]
    if len(matching) != 1 or matching[0] != tick:
        raise ValueError("Witness does not identify exactly one signed rental print")
    if witness.get("tick_sha256") != _digest({"day": day, **tick}):
        raise ValueError("Witness print digest differs")
    source_ids = witness["source_observation_ids"]
    if tick.get("source_observation_ids") != source_ids or tick.get("synthetic") is not False:
        raise ValueError("Rental source list or evidence classification differs")
    observations = witness.get("observations")
    reviews = witness.get("reviews")
    if not isinstance(observations, list) or not isinstance(reviews, list):
        raise ValueError("Witness is missing source observations or reviews")
    by_id = {item.get("id"): item for item in observations if isinstance(item, dict)}
    if len(by_id) != len(observations) or set(by_id) != set(source_ids):
        raise ValueError("Witness source observations are incomplete or duplicated")
    review_by_observation = {item: [] for item in source_ids}
    for review in reviews:
        observation_id = review.get("observation_id")
        if observation_id not in review_by_observation:
            raise ValueError("Witness contains an unrelated review")
        review_by_observation[observation_id].append(review)
    total_volume = Decimal(0)
    participants = {}
    source_references = set()
    dates = set()
    source_reconciliation = {"observations": [], "reviews": []}
    permission_attestations = []
    trades = []
    for observation_id in source_ids:
        observation = by_id[observation_id]
        data = observation.get("data")
        if not isinstance(data, dict) or observation.get("permission_sha256") is None:
            raise ValueError("Rental source lacks permission evidence")
        source_input = data.get("input")
        if not isinstance(source_input, dict):
            raise ValueError("Rental source input is missing")
        if (
            source_input.get("sku") != record["sku"]
            or source_input.get("source_reference") != observation.get("source_reference")
            or source_input.get("participant") != observation.get("participant")
            or source_input.get("observed_on") != observation.get("observed_on")
            or Decimal(str(source_input.get("price"))) != Decimal(str(observation.get("price")))
            or Decimal(str(source_input.get("volume"))) != Decimal(str(observation.get("volume")))
            or source_input.get("arm_length") is not True
            or source_input.get("share_permission") is not True
            or source_input.get("evidence_sha256") != data.get("evidence_sha256")
            or source_input.get("evidence_reference") != data.get("evidence_reference")
        ):
            raise ValueError("Rental source evidence bindings differ")
        if observation["source_reference"] in source_references:
            raise ValueError("Rental witness repeats a source reference")
        source_references.add(observation["source_reference"])
        evidence_digest = source_input.get("evidence_sha256")
        if evidence_digest not in (evidence_artifacts or {}) and not allow_missing_artifacts:
            raise ValueError(f"Rental evidence bytes not supplied for {evidence_digest}")
        if evidence_digest in (evidence_artifacts or {}):
            artifact = Path((evidence_artifacts or {})[evidence_digest]).read_bytes()
            if sha256(artifact).hexdigest() != evidence_digest:
                raise ValueError("Rental evidence bytes do not match their declared digest")
        permission = source_input.get("permission_evidence")
        if not isinstance(permission, dict) or permission.get("permission_sha256") != observation["permission_sha256"]:
            raise ValueError("Rental permission does not bind the indexed permission digest")
        permission_report = verify_permission_attestation(
            permission, permission_trust_bundle,
            expected_bundle_sha256=permission_trust_bundle_sha256,
        )
        saved = data.get("permission_attestation_verification") or {}
        if any(saved.get(key) != permission_report.get(key) for key in ("key_id", "statement_sha256", "trust_bundle_sha256")):
            raise ValueError("Stored grantor signature verification differs")
        allowed = {"retain", "anonymize", "index", "credit_decision"}
        if not allowed.issubset(set(permission.get("allowed_uses", []))):
            raise ValueError("Rental permission claim omits a required use")
        effective = date.fromisoformat(permission["effective_on"])
        expires = date.fromisoformat(permission["expires_on"])
        observed_on = date.fromisoformat(observation["observed_on"])
        print_day = date.fromisoformat(day)
        if not (effective <= observed_on <= expires and effective <= print_day <= expires):
            raise ValueError("Rental permission dates do not cover the observation and print")
        history_requested = bool(permission_history or permission_revocations)
        if not history_requested and not (effective <= datetime.now(timezone.utc).date() <= expires):
            raise ValueError("Rental permission claim is not active for current evaluation")
        permission_digest = permission.get("permission_sha256")
        if permission_digest not in (permission_artifacts or {}) and not allow_missing_artifacts:
            raise ValueError(f"Permission artifact bytes not supplied for {permission_digest}")
        for digest, path in (permission_artifacts or {}).items():
            if digest == permission_digest and sha256(Path(path).read_bytes()).hexdigest() != digest:
                raise ValueError("Permission artifact bytes do not match their declared digest")
        required_reviews = review_by_observation[observation_id]
        if len(required_reviews) != 2 or len({item.get("reviewer") for item in required_reviews}) != 2 or any(item.get("decision") != "accept" for item in required_reviews):
            raise ValueError("Each rental source requires two distinct accepted reviews")
        for review in required_reviews:
            _verify_review(review, observation, trust_bundle)
        permission_attestations.append(permission_report)
        source_reconciliation["observations"].append(observation)
        source_reconciliation["reviews"].extend({
            "observation_id": review["observation_id"], "review_id": review["id"],
            "reviewer": review["reviewer"], "decision": review["decision"],
            "evidence_reference": review["data"]["evidence_reference"],
            "observation_sha256": review["data"]["observation_sha256"],
            "statement_sha256": review["data"]["statement_sha256"],
            "attestation": review["data"]["attestation"],
        } for review in required_reviews)
        participant = observation["participant"]
        volume = Decimal(observation["volume"])
        price = Decimal(observation["price"])
        trades.append(Trade(
            reference=observation_id, participant=participant,
            day=date.fromisoformat(observation["observed_on"]),
            price=price, volume=volume, arm_length=True,
            family="rental_dscr", sku=record["sku"],
        ))
        if participant in participants:
            participants[participant][0] += volume
            participants[participant][1] += volume * price
        else:
            participants[participant] = [volume, volume * price]
        total_volume += volume
        dates.add(observed_on)
    if any(item.get("decision") != "accept" for item in reviews):
        raise ValueError("Witness includes a rejected rental review")
    history_requested = bool(permission_history or permission_revocations)
    revocations = witness.get("permission_withdrawals", [])
    for withdrawal in revocations:
        verify_permission_revocation(
            withdrawal, permission_trust_bundle,
            expected_bundle_sha256=permission_trust_bundle_sha256,
        )
        if not history_requested:
            for observation in observations:
                permission = observation.get("data", {}).get("input", {}).get("permission_evidence", {})
                if permission.get("permission_sha256") == withdrawal.get("permission_sha256") and any(
                    revocation_applies(withdrawal, grantor=permission.get("grantor"),
                                       permission_sha256=permission.get("permission_sha256"),
                                       use=use, as_of=datetime.now(timezone.utc).date())
                    for use in {"retain", "anonymize", "index", "credit_decision"}
                ):
                    raise ValueError("Rental permission has an effective signed withdrawal")
    total = sum((values[0] for values in participants.values()), Decimal(0))
    if len(participants) < 10 or total < 100 or len(dates) < 2:
        raise ValueError("Rental window fails the minimum liquidity policy")
    remaining = dict(participants)
    budget = Decimal(1)
    weights = {}
    cap = Decimal("0.1")
    while remaining:
        total_remaining = sum((value[0] for value in remaining.values()), Decimal(0))
        overweight = [
            key
            for key, (part_volume, _paid) in remaining.items()
            if budget * part_volume > cap * total_remaining
        ]
        if not overweight:
            weights.update({key: budget * value[0] / total_remaining for key, value in remaining.items()})
            break
        for key in overweight:
            weights[key] = cap
            budget -= cap
            del remaining[key]
    value = sum((weights[key] * paid / volume for key, (volume, paid) in participants.items()), Decimal(0))
    if abs(Decimal(str(tick.get("value"))) - value) > Decimal("0.000000000001"):
        raise ValueError("Rental VWAP differs from independently replayed sources")
    if tick.get("volume") != float(total) or tick.get("participants") != len(participants) or abs(Decimal(str(tick.get("max_share_pct"))) - max(weights.values()) * 100) > Decimal("0.00000001"):
        raise ValueError("Rental liquidity or concentration metrics differ")
    expected_reviews = sorted(
        [{"observation_id": item["observation_id"], "review_id": item["id"],
          "reviewer": item["reviewer"], "decision": item["decision"],
          "evidence_reference": item["data"]["evidence_reference"],
          "observation_sha256": item["data"]["observation_sha256"],
          "statement_sha256": item["data"]["statement_sha256"],
          "attestation": item["data"]["attestation"]} for item in reviews],
        key=lambda item: (item["observation_id"], item["reviewer"], item["review_id"]),
    )
    if tick.get("source_reviews") != expected_reviews:
        raise ValueError("Public print review evidence differs from the witness")
    source_reconciliation["observations"].sort(key=lambda item: item["id"])
    source_reconciliation["reviews"].sort(key=lambda item: (item["observation_id"], item["reviewer"], item["review_id"]))
    if tick.get("source_reconciliation_sha256") != _digest(source_reconciliation):
        raise ValueError("Source reconciliation digest differs")
    if (tick.get("permission_status") != "REVIEWED_PERMISSION_CLAIM"
        or tick.get("credit_decision_use_status") != "DECLARED_FOR_ALL_SOURCES"
        or tick.get("anonymize_use_status") != "DECLARED_FOR_ALL_SOURCES"
        or tick.get("permission_attestation_status") != "VERIFIED_FOR_ALL_SOURCES"):
        raise ValueError("Public rental permission status is incomplete")
    if tick.get("permission_trust_bundle_sha256") != [permission_trust_bundle_sha256]:
        raise ValueError("Print was settled under another permission trust bundle")
    window = Window(
        family="rental_dscr", sku=record["sku"], day=date.fromisoformat(day),
        trades=trades, synthetic=False,
    )
    if tick.get("manifest") != sha256(window.model_dump_json().encode()).hexdigest():
        raise ValueError("Rental source manifest differs from the independently reconstructed window")
    report = {
        "status": (
            "VERIFIED_SIGNED_RENTAL_PRINT_AND_SOURCE_BYTES"
            if all(item["data"].get("evidence_sha256") in (evidence_artifacts or {}) for item in observations)
            and all(item.get("permission_sha256") in (permission_artifacts or {}) for item in observations)
            else "VERIFIED_SIGNED_PRINT_AND_DECLARED_SOURCE_DIGESTS; SOURCE BYTES INCOMPLETE"
        ),
        "institutional_acceptance": False,
        "tick_sha256": witness["tick_sha256"],
        "source_observation_count": len(observations),
        "review_count": len(reviews),
        "participant_count": len(participants),
        "permission_attestation_count": len(permission_attestations),
        "source_reconciliation_sha256": tick["source_reconciliation_sha256"],
        "source_evidence_bytes_status": (
            "ALL_SOURCE_AND_PERMISSION_BYTES_DIGEST_MATCHED"
            if all(item["data"].get("evidence_sha256") in (evidence_artifacts or {}) for item in observations)
            and all(item.get("permission_sha256") in (permission_artifacts or {}) for item in observations)
            else "SOURCE_OR_PERMISSION_BYTES_NOT_SUPPLIED; INSPECTION_ONLY"
        ),
        "scope": "SIGNATURES, PINNED_KEY_STATUS, DECLARED_PERMISSION_SCOPE, IMMUTABLE DIGEST BINDINGS, AND VWAP REPLAY; DOES NOT ESTABLISH LEGAL AUTHORITY, SOURCE IDENTITY, UNDERLYING SERVICE DELIVERY, OR INSTITUTIONAL ACCEPTANCE",
    }
    if history_requested:
        from packages.oracle.permission_revocation import canonical_revocation_bytes

        evaluated_on = permission_evaluated_on or datetime.now(timezone.utc).date()
        revocation_entries = []
        seen_revocations = set()
        for entry in permission_revocations or []:
            digest = entry["sha256"] if isinstance(entry, dict) and "sha256" in entry else _digest(entry)
            claim = entry["claim"] if isinstance(entry, dict) and "claim" in entry else entry
            stmt_key = sha256(canonical_revocation_bytes(claim)).hexdigest()
            if stmt_key not in seen_revocations:
                seen_revocations.add(stmt_key)
                revocation_entries.append({"sha256": digest, "claim": claim})
        for item in revocations:
            stmt_key = sha256(canonical_revocation_bytes(item)).hexdigest()
            if stmt_key not in seen_revocations:
                seen_revocations.add(stmt_key)
                revocation_entries.append({"sha256": _digest(item), "claim": item})
        report["permission_history"] = replay_permission_history(
            witness,
            permission_trust_bundle,
            permission_trust_bundle_sha256,
            revocation_entries,
            evaluated_on,
        )
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("witness", type=Path)
    parser.add_argument("--trust-bundle", type=Path, required=True)
    parser.add_argument("--trust-bundle-sha256", required=True)
    parser.add_argument("--permission-trust-bundle", type=Path, required=True)
    parser.add_argument("--permission-trust-bundle-sha256", required=True)
    parser.add_argument("--evidence", action="append", default=[], metavar="SHA256=PATH")
    parser.add_argument("--permission-record", action="append", default=[], metavar="SHA256=PATH")
    parser.add_argument("--permission-revocation", action="append", default=[], type=Path, metavar="PATH")
    parser.add_argument("--permission-history", action="store_true",
                        help="independently replay declared permission expiry and withdrawal claims")
    parser.add_argument("--permission-evaluated-on", metavar="YYYY-MM-DD",
                        help="explicit UTC date for permission-history evaluation")
    parser.add_argument("--allow-missing-artifacts", action="store_true",
                        help="inspection only: permit source or permission bytes to be absent")
    args = parser.parse_args(argv)
    if args.permission_evaluated_on and not (args.permission_history or args.permission_revocation):
        parser.error("--permission-evaluated-on requires --permission-history or --permission-revocation")
    evaluated_on = None
    if args.permission_history or args.permission_revocation:
        raw_date = args.permission_evaluated_on or datetime.now(timezone.utc).date().isoformat()
        try:
            evaluated_on = date.fromisoformat(raw_date)
        except ValueError:
            parser.error("--permission-evaluated-on must use a valid YYYY-MM-DD date")
        if evaluated_on.isoformat() != raw_date:
            parser.error("--permission-evaluated-on must use canonical YYYY-MM-DD form")
    try:
        trust, _ = load_pinned_bundle(args.trust_bundle, args.trust_bundle_sha256)
        permission_trust, permission_digest = load_permission_bundle(args.permission_trust_bundle, args.permission_trust_bundle_sha256)
        def artifacts(items):
            result = {}
            for item in items:
                digest, separator, filename = item.partition("=")
                if not separator or not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise ValueError("Artifact reference must be SHA256=PATH")
                result[digest] = filename
            return result
        revocation_artifacts = []
        for path in args.permission_revocation:
            raw_bytes = path.read_bytes()
            claim = strict_json_loads(raw_bytes.decode("utf-8"))
            if not isinstance(claim, dict):
                raise ValueError(f"Expected JSON object in {path}")
            revocation_artifacts.append({
                "sha256": sha256(raw_bytes).hexdigest(),
                "claim": claim,
            })
        report = verify_rental_oracle_witness(
            _read(args.bundle), _read(args.witness), trust_bundle=trust,
            permission_trust_bundle=permission_trust,
            permission_trust_bundle_sha256=permission_digest,
            permission_artifacts=artifacts(args.permission_record),
            evidence_artifacts=artifacts(args.evidence),
            allow_missing_artifacts=args.allow_missing_artifacts,
            permission_history=args.permission_history,
            permission_evaluated_on=evaluated_on,
            permission_revocations=revocation_artifacts,
        )
    except (OSError, KeyError, TypeError, ValueError, InvalidSignature) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
