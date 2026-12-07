"""Convert an explicitly mapped servicing feed to the statement CSV intake shape.

This offline adapter binds feed records to a supplied CSV snapshot and preserves
source claims in a sidecar. Partner intake also binds the bytes of a separately
supplied authorization artifact by digest. Signed partner format /4 carries an
Ed25519 attestation, but conversion does not verify the key or legal authority;
the API checks the signature against a deployment-pinned source trust bundle.
Neither conversion nor API import verifies cash or posts transactions. The
offline reviewer can recheck the same signature when supplied the pinned trust
bundle.
"""

import argparse
import csv
from datetime import date, datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
from packages.reviewer.strict_json import loads as strict_json_loads

SYNTHETIC_FEED_FORMAT = "computecredit-servicing-intake/1"
PARTNER_FEED_FORMAT = "computecredit-servicing-intake/3"
SIGNED_PARTNER_FEED_FORMAT = "computecredit-servicing-intake/4"
SYNTHETIC_MANIFEST_FORMAT = "computecredit-servicing-conversion/1"
PARTNER_MANIFEST_FORMAT = "computecredit-servicing-conversion/3"
SIGNED_PARTNER_MANIFEST_FORMAT = "computecredit-servicing-conversion/4"
MAX_CENTS = 9_000_000_000_000_000
SHA256 = re.compile(r"^[0-9a-f]{64}$")
SOURCE_COLUMNS = (
    "source_record_reference", "transaction_reference", "rack_reference", "action",
    "amount_cents", "currency", "effective_at", "received_at", "source_status",
)


def _date(value, field):
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date or timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a UTC offset")
    return parsed


def _required_text(obj, key, maximum=500):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"{key} must be a non-empty string of at most {maximum} characters")
    return value


def _csv_identifier(obj, key, maximum):
    value = _required_text(obj, key, maximum)
    if value != value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{key} must not contain surrounding whitespace or control characters")
    return value


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_source_rows(path, records, *, require_exact=True):
    """Bind mapped feed rows to canonical CSV records in the supplied snapshot."""
    if not isinstance(records, list) or any(not isinstance(record, dict) for record in records):
        raise ValueError("Feed records must be objects before source rows can be verified")
    try:
        source_text = Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Source snapshot must be UTF-8 CSV") from exc
    reader = csv.DictReader(io.StringIO(source_text, newline=""))
    if reader.fieldnames is None or len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError("Source snapshot must have unique CSV column names")
    if tuple(reader.fieldnames) != SOURCE_COLUMNS:
        raise ValueError("Source snapshot columns do not match the documented servicing mapping")

    source_rows = {}
    for number, row in enumerate(reader, start=2):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"Source snapshot row {number} has the wrong number of columns")
        reference = row["source_record_reference"]
        if reference in source_rows:
            raise ValueError(f"Duplicate source record reference: {reference}")
        canonical = io.StringIO(newline="")
        csv.writer(canonical, lineterminator="\n").writerow(row[column] for column in SOURCE_COLUMNS)
        source_rows[reference] = (row, hashlib.sha256(canonical.getvalue().encode("utf-8")).hexdigest())

    references = [record.get("source_record_reference") for record in records]
    if any(not isinstance(reference, str) for reference in references):
        raise ValueError("Feed records must identify their source records")
    if len(references) != len(set(references)):
        raise ValueError("Feed source record references must be unique")
    if (require_exact and set(source_rows) != set(references)) or not set(references) <= set(source_rows):
        raise ValueError("Feed source record references do not match the source snapshot")
    for record in records:
        reference = record["source_record_reference"]
        source_row, row_digest = source_rows[reference]
        for column in SOURCE_COLUMNS:
            record_value = str(record.get(column))
            source_value = source_row[column]
            if column in {"effective_at", "received_at"}:
                try:
                    record_value = datetime.fromisoformat(record_value.replace("Z", "+00:00")).isoformat()
                    source_value = datetime.fromisoformat(source_value.replace("Z", "+00:00")).isoformat()
                except ValueError as exc:
                    raise ValueError(f"Invalid timestamp for source record {reference}") from exc
            if record_value != source_value:
                raise ValueError(f"Feed field {column} does not match source record {reference}")
        if record.get("source_record_sha256") != row_digest:
            raise ValueError(f"Feed source_record_sha256 does not match source record {reference}")
    return len(source_rows)


def convert(
    feed,
    *,
    source_snapshot_path,
    source_snapshot_sha256,
    authorization_record_path=None,
    statement_reference,
    period_start,
    period_end,
    include_statuses,
):
    """Return (statement_csv, provenance_manifest) for a validated feed envelope."""
    if not isinstance(feed, dict):
        raise ValueError("Expected a servicing feed object")
    classification = feed.get("evidence_classification")
    if classification not in {"SYNTHETIC_SCENARIO", "PARTNER_AUTHORIZED"}:
        raise ValueError("Unknown feed evidence classification")
    if classification == "SYNTHETIC_SCENARIO":
        if feed.get("format") != SYNTHETIC_FEED_FORMAT:
            raise ValueError(f"Synthetic feeds must use {SYNTHETIC_FEED_FORMAT}")
        scenario_label = _required_text(feed, "scenario_label", 160)
        authorization_sha256 = None
        manifest_format = SYNTHETIC_MANIFEST_FORMAT
        allowed_feed_keys = {
            "format", "evidence_classification", "scenario_label", "facility_reference",
            "source_system", "source_snapshot_sha256", "snapshot_at", "records",
        }
    else:
        feed_format = feed.get("format")
        if feed_format not in {PARTNER_FEED_FORMAT, SIGNED_PARTNER_FEED_FORMAT}:
            raise ValueError(f"New partner feeds must use {SIGNED_PARTNER_FEED_FORMAT}")
        scenario_label = None
        _required_text(feed, "authorization_reference")
        authorization_sha256 = _required_text(feed, "authorization_sha256", 64)
        if not SHA256.fullmatch(authorization_sha256):
            raise ValueError("authorization_sha256 must be lowercase SHA-256")
        if authorization_record_path is None:
            raise ValueError("Authorization record file is required for partner feeds")
        if file_sha256(authorization_record_path) != authorization_sha256:
            raise ValueError("Authorization record file digest does not match the servicing feed")
        authorization_claims = feed.get("authorization_claims")
        if not isinstance(authorization_claims, dict) or set(authorization_claims) != {
            "authorization_reference", "grantor_reference", "recipient_reference",
            "facility_reference", "source_system", "effective_on", "valid_until",
            "permitted_uses",
        }:
            raise ValueError("Partner feeds require the complete declared authorization scope")
        if feed_format == SIGNED_PARTNER_FEED_FORMAT:
            authorization_attestation = feed.get("authorization_attestation")
            if (
                not isinstance(authorization_attestation, dict)
                or set(authorization_attestation)
                != {"key_id", "signer_reference", "signature"}
            ):
                raise ValueError("Signed partner feeds require an authorization attestation")
            if (
                not isinstance(authorization_attestation.get("key_id"), str)
                or not re.fullmatch(r"[0-9a-f]{16}", authorization_attestation["key_id"])
                or not isinstance(authorization_attestation.get("signer_reference"), str)
                or not authorization_attestation["signer_reference"].strip()
                or len(authorization_attestation["signer_reference"]) > 160
                or not isinstance(authorization_attestation.get("signature"), str)
                or not re.fullmatch(r"[0-9a-f]{128}", authorization_attestation["signature"])
            ):
                raise ValueError("Invalid servicing authorization attestation")
            manifest_format = SIGNED_PARTNER_MANIFEST_FORMAT
        else:
            authorization_attestation = None
            manifest_format = PARTNER_MANIFEST_FORMAT
        allowed_feed_keys = {
            "format", "evidence_classification", "authorization_reference", "facility_reference",
            "authorization_sha256", "authorization_claims", "source_system", "source_snapshot_sha256",
            "snapshot_at", "records",
        }
        if feed_format == SIGNED_PARTNER_FEED_FORMAT:
            allowed_feed_keys.add("authorization_attestation")
    if classification == "SYNTHETIC_SCENARIO" and authorization_record_path is not None:
        raise ValueError("Synthetic feeds must not be paired with a partner authorization record")
    if set(feed) != allowed_feed_keys:
        raise ValueError("Feed has missing or unsupported top-level fields")
    facility = _required_text(feed, "facility_reference", 128)
    source_system = _required_text(feed, "source_system", 160)
    snapshot_at = _date(feed.get("snapshot_at"), "snapshot_at")
    if classification == "PARTNER_AUTHORIZED":
        claims = authorization_claims
        for key in (
            "authorization_reference", "grantor_reference", "recipient_reference",
            "facility_reference", "source_system",
        ):
            _required_text(claims, key, 160)
        if claims["authorization_reference"] != feed["authorization_reference"]:
            raise ValueError("Authorization claims reference does not match the feed")
        if claims["facility_reference"] != facility or claims["source_system"] != source_system:
            raise ValueError("Authorization claims do not cover the declared facility and source system")
        if claims["grantor_reference"] == claims["recipient_reference"]:
            raise ValueError("Authorization grantor and recipient references must differ")
        try:
            effective_on = date.fromisoformat(claims["effective_on"])
            valid_until = date.fromisoformat(claims["valid_until"])
        except (TypeError, ValueError) as exc:
            raise ValueError("Authorization scope dates must use YYYY-MM-DD") from exc
        if effective_on > valid_until:
            raise ValueError("Authorization effective date follows its expiry")
        if not effective_on <= snapshot_at.date() <= valid_until:
            raise ValueError("Authorization scope does not cover the source snapshot date")
        if (
            not isinstance(claims["permitted_uses"], list)
            or any(not isinstance(value, str) for value in claims["permitted_uses"])
            or len(claims["permitted_uses"]) != len(set(claims["permitted_uses"]))
            or set(claims["permitted_uses"])
            != {"servicing_reconciliation", "evidence_retention"}
        ):
            raise ValueError("Authorization scope must declare servicing reconciliation and evidence retention")
    else:
        authorization_claims = None
    source_digest = _required_text(feed, "source_snapshot_sha256", 64)
    if not SHA256.fullmatch(source_digest):
        raise ValueError("source_snapshot_sha256 must be lowercase SHA-256")
    if source_snapshot_sha256 != source_digest:
        raise ValueError("Source snapshot file digest does not match the servicing feed")
    verify_source_rows(source_snapshot_path, feed.get("records", []))
    if not isinstance(include_statuses, set) or not include_statuses:
        raise ValueError("Explicitly select one or more source statuses to include")
    if any(not isinstance(status, str) or not status.strip() for status in include_statuses):
        raise ValueError("Included source statuses must be non-empty strings")
    try:
        start = date.fromisoformat(period_start)
        end = date.fromisoformat(period_end)
    except (TypeError, ValueError) as exc:
        raise ValueError("Statement period must use YYYY-MM-DD dates") from exc
    if end < start:
        raise ValueError("Statement period end must not precede its start")
    statement_reference = statement_reference.strip()
    if not statement_reference or len(statement_reference) > 160:
        raise ValueError("Statement reference must contain 1 to 160 characters")
    records = feed.get("records")
    if not isinstance(records, list) or not 1 <= len(records) <= 5000:
        raise ValueError("Feed records must contain 1 to 5000 rows")

    included = []
    excluded = []
    seen_references = set()
    for number, row in enumerate(records, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Feed record {number} must be an object")
        allowed_record_keys = {
            "source_record_reference", "source_record_sha256", "transaction_reference",
            "rack_reference", "action", "amount_cents", "currency", "effective_at",
            "received_at", "source_status", "receipt_evidence",
        }
        if set(row) != allowed_record_keys:
            raise ValueError(f"Feed record {number} has missing or unsupported fields")
        ref = _csv_identifier(row, "transaction_reference", 160)
        if ref in seen_references:
            raise ValueError(f"Duplicate transaction reference: {ref}")
        seen_references.add(ref)
        source_ref = _required_text(row, "source_record_reference")
        source_hash = _required_text(row, "source_record_sha256", 64)
        if not SHA256.fullmatch(source_hash):
            raise ValueError(f"Invalid source_record_sha256 for {ref}")
        rack = _csv_identifier(row, "rack_reference", 100)
        action = row.get("action")
        if action not in {"book", "release", "repay"}:
            raise ValueError(f"Unsupported servicing action for {ref}")
        amount = row.get("amount_cents")
        if not isinstance(amount, int) or isinstance(amount, bool) or not 0 < amount <= MAX_CENTS:
            raise ValueError(f"Invalid integer USD cents for {ref}")
        if row.get("currency") != "USD":
            raise ValueError(f"Unsupported currency for {ref}; only USD is supported")
        _date(row.get("effective_at"), f"effective_at for {ref}")
        received_at = _date(row.get("received_at"), f"received_at for {ref}")
        if received_at > snapshot_at:
            raise ValueError(f"Record {ref} was received after the source snapshot")
        source_status = _required_text(row, "source_status", 100)
        receipt = row.get("receipt_evidence")
        receipt_status = "NOT_PROVIDED"
        receipt_claim = None
        if receipt is not None:
            if not isinstance(receipt, dict):
                raise ValueError(f"receipt_evidence for {ref} must be an object or null")
            if set(receipt) != {
                "evidence_reference", "artifact_sha256", "source",
                "related_transaction_reference", "source_payment_reference",
                "amount_cents", "currency", "settled_at",
            }:
                raise ValueError(f"Receipt evidence for {ref} has missing or unsupported fields")
            if receipt.get("related_transaction_reference") != ref:
                raise ValueError(f"Receipt evidence for {ref} names a different transaction")
            receipt_amount = receipt.get("amount_cents")
            if (
                not isinstance(receipt_amount, int)
                or isinstance(receipt_amount, bool)
                or receipt_amount != amount
                or receipt.get("currency") != "USD"
            ):
                raise ValueError(f"Receipt evidence amount or currency does not match {ref}")
            if action != "repay":
                raise ValueError(f"Cash receipt evidence is supported only for repayments: {ref}")
            receipt_digest = _required_text(receipt, "artifact_sha256", 64)
            if not SHA256.fullmatch(receipt_digest):
                raise ValueError(f"Invalid receipt artifact SHA-256 for {ref}")
            evidence_reference = _required_text(receipt, "evidence_reference")
            evidence_source = _required_text(receipt, "source", 160)
            source_payment_reference = _required_text(receipt, "source_payment_reference", 160)
            settled_at = _date(receipt.get("settled_at"), f"settled_at for {ref}")
            if settled_at > snapshot_at:
                raise ValueError(f"Receipt settlement follows the source snapshot for {ref}")
            receipt_status = "REPORTED_UNVERIFIED"
            receipt_claim = {
                "evidence_reference": evidence_reference,
                "artifact_sha256": receipt_digest,
                "source": evidence_source,
                "related_transaction_reference": ref,
                "source_payment_reference": source_payment_reference,
                "amount_cents": receipt_amount,
                "currency": "USD",
                "settled_at": receipt["settled_at"],
            }

        entry = {
            "source_record_reference": source_ref,
            "source_record_sha256": source_hash,
            "transaction_reference": ref,
            "rack_reference": rack,
            "action": action,
            "amount_cents": amount,
            "currency": "USD",
            "effective_at": row["effective_at"],
            "received_at": row["received_at"],
            "source_status": source_status,
            "receipt_status": receipt_status,
            "receipt_evidence": receipt_claim,
        }
        if source_status in include_statuses:
            included.append(entry)
        else:
            excluded.append({
                "source_record_reference": source_ref,
                "source_record_sha256": source_hash,
                **{column: row[column] for column in SOURCE_COLUMNS if column != "source_record_reference"},
                "receipt_status": receipt_status,
                "receipt_evidence": receipt_claim,
            })

    rows = sorted(included, key=lambda item: item["transaction_reference"])
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["reference", "rack", "action", "amount_cents"])
    for row in rows:
        writer.writerow([
            row["transaction_reference"],
            row["rack_reference"],
            row["action"],
            row["amount_cents"],
        ])
    csv_text = output.getvalue()
    if len(csv_text.encode("utf-8")) > 500000:
        raise ValueError("Generated statement CSV exceeds the 500 KB import limit")
    limitations = [
        "Source status selection is an operator mapping and is not an institutional approval.",
        "Receipt evidence is reported but remains unverified; this conversion does not prove cash settlement.",
        "Snapshot and canonical row hashes bind the supplied bytes and mapped fields, not source authority or partner authorization.",
    ]
    if authorization_sha256 is not None:
        limitations.append(
            "Authorization claims are operator-declared and checked for facility, source, purpose, and snapshot-date consistency; the verifier does not authenticate the grantor, recipient, or legal instrument."
        )
        if feed.get("authorization_attestation"):
            limitations.append(
                "Authorization attestation signatures are checked at API import against a pinned source trust bundle; key control does not prove legal authority or claim truth."
            )
    manifest = {
        "format": manifest_format,
        "evidence_classification": classification,
        "scenario_label": scenario_label,
        "authorization_reference": feed.get("authorization_reference"),
        "authorization_sha256": authorization_sha256,
        "authorization_claims": authorization_claims,
        "authorization_attestation": (
            feed.get("authorization_attestation")
            if classification == "PARTNER_AUTHORIZED"
            else None
        ),
        "facility_reference": facility,
        "source_system": source_system,
        "source_snapshot_sha256": source_digest,
        "snapshot_at": feed["snapshot_at"],
        "statement_reference": statement_reference,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "included_source_statuses": sorted(include_statuses),
        "included_records": rows,
        "excluded_records": sorted(excluded, key=lambda item: item["transaction_reference"]),
        "statement_csv_sha256": hashlib.sha256(csv_text.encode()).hexdigest(),
        "limitations": limitations,
    }
    return csv_text, manifest


def _write_private(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
        stream.write(content)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("feed", type=Path)
    parser.add_argument("--source-snapshot", type=Path, required=True)
    parser.add_argument(
        "--authorization-record",
        type=Path,
        help="Required for PARTNER_AUTHORIZED feeds; its digest must match authorization_sha256.",
    )
    parser.add_argument("--output-base", type=Path, required=True)
    parser.add_argument("--statement-reference", required=True)
    parser.add_argument("--period-start", required=True)
    parser.add_argument("--period-end", required=True)
    parser.add_argument(
        "--include-status", action="append", dest="include_statuses", required=True,
        help="Exact source status to include; repeat for each status approved for comparison.",
    )
    args = parser.parse_args(argv)
    try:
        feed = strict_json_loads(args.feed.read_text(encoding="utf-8"))
        csv_text, manifest = convert(
            feed,
            source_snapshot_path=args.source_snapshot,
            source_snapshot_sha256=file_sha256(args.source_snapshot),
            authorization_record_path=args.authorization_record,
            statement_reference=args.statement_reference,
            period_start=args.period_start,
            period_end=args.period_end,
            include_statuses=set(args.include_statuses),
        )
        csv_path = args.output_base.with_suffix(".csv")
        manifest_path = args.output_base.with_suffix(".manifest.json")
        _write_private(csv_path, csv_text)
        _write_private(
            manifest_path,
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"servicing feed conversion failed: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {csv_path} and {manifest_path} with mode 0600")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
