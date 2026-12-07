"""Validate the structure and completeness of saved access-audit export pages.

This checks pagination continuity and cross-record consistency. It cannot
authenticate the API origin or prove that records were not omitted before
capture; retain authenticated source and collection evidence separately.
"""

import argparse
from datetime import datetime
from hashlib import sha256
import json
import re
from pathlib import Path
import sys
from packages.reviewer.strict_json import loads as strict_json_loads


def _timestamp(value, field):
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed


def _cursor(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"before", "before_request_id"}:
        raise ValueError("cursor must contain before and before_request_id")
    request_id = value["before_request_id"]
    if not isinstance(request_id, str) or not request_id:
        raise ValueError("cursor request ID is invalid")
    return (_timestamp(value["before"], "cursor timestamp"), request_id)


def verify_pages(pages, *, expected_workspace_id=None):
    errors = []
    if not isinstance(pages, list) or not pages:
        return {
            "format": "computecredit-access-audit-export-verification/1",
            "status": "INVALID",
            "errors": ["export must contain at least one page"],
            "page_count": 0,
            "record_count": 0,
            "incomplete_outcome_count": 0,
            "workspace_id": None,
            "source_authenticity": "NOT_ESTABLISHED",
            "institutional_acceptance": False,
        }

    request_ids = set()
    workspace_id = expected_workspace_id
    incomplete_outcomes = 0
    self_export_pending_outcomes = 0
    unresolved_incomplete_outcomes = 0
    write_recovery_states = []
    expected_cursor = None
    ended = False
    for page_number, page in enumerate(pages, start=1):
        prefix = f"page {page_number}"
        if ended:
            errors.append(f"{prefix} appears after the terminal page")
        if not isinstance(page, dict) or not isinstance(page.get("records"), list):
            errors.append(f"{prefix} must contain a records array")
            continue
        if "cursor" not in page or "next_cursor" not in page:
            errors.append(f"{prefix} must include cursor and next_cursor fields")
            continue
        try:
            current_cursor = _cursor(page.get("cursor"))
            next_cursor = _cursor(page.get("next_cursor"))
        except ValueError as exc:
            errors.append(f"{prefix}: {exc}")
            continue
        if current_cursor != expected_cursor:
            errors.append(f"{prefix} cursor does not continue the previous page")
        records = page["records"]
        if len(records) > 200:
            errors.append(f"{prefix} exceeds the maximum page size")
        previous_key = None
        page_keys = []
        for record_number, record in enumerate(records, start=1):
            record_prefix = f"{prefix} record {record_number}"
            if not isinstance(record, dict):
                errors.append(f"{record_prefix} must be an object")
                continue
            request_id = record.get("request_id")
            if not isinstance(request_id, str) or not request_id:
                errors.append(f"{record_prefix} has an invalid request ID")
                continue
            if request_id in request_ids:
                errors.append(f"{record_prefix} duplicates a request ID")
            request_ids.add(request_id)
            try:
                attempted = _timestamp(record.get("attempted_at"), "attempted_at")
                record_key = (attempted, request_id)
            except ValueError as exc:
                errors.append(f"{record_prefix}: {exc}")
                continue
            if previous_key is not None and not previous_key > record_key:
                errors.append(f"{prefix} records are not strictly ordered newest first")
            if current_cursor is not None and not record_key < current_cursor:
                errors.append(f"{record_prefix} is not older than its requested cursor")
            previous_key = record_key
            page_keys.append(record_key)

            row_workspace = record.get("workspace_id")
            if not isinstance(row_workspace, str) or not row_workspace:
                errors.append(f"{record_prefix} has no workspace reference")
            elif workspace_id is None:
                workspace_id = row_workspace
            elif row_workspace != workspace_id:
                errors.append(f"{record_prefix} belongs to a different workspace")
            if record.get("decision") not in {"ALLOW", "DENY"}:
                errors.append(f"{record_prefix} has an invalid attempt decision")

            provenance_fields = (
                "role",
                "identity_policy_sha256",
                "identity_groups_sha256",
                "resource_grants_sha256",
                "assertion_jti_sha256",
                "oidc_signing_key_id",
                "oidc_id_token_sha256",
            )
            if any(field in record for field in provenance_fields):
                for field in provenance_fields:
                    value = record.get(field)
                    if field == "role":
                        if value is not None and (
                            not isinstance(value, str) or not value or len(value) > 32
                        ):
                            errors.append(f"{record_prefix} has an invalid identity role")
                    elif field == "oidc_signing_key_id":
                        if value is not None and (
                            not isinstance(value, str) or not value or len(value) > 256
                        ):
                            errors.append(f"{record_prefix} has an invalid OIDC key ID")
                    elif value is not None and (
                        not isinstance(value, str)
                        or not re.fullmatch(r"[0-9a-f]{64}", value)
                    ):
                        errors.append(f"{record_prefix} has an invalid {field}")

            response_status = record.get("response_status")
            socket_close_code = record.get("socket_close_code")
            completed_value = record.get("completed_at")
            outcome_decision = record.get("outcome_decision")
            outcome_trace = record.get("outcome_trace")
            outcome_snapshot = record.get("outcome_snapshot")
            if (
                response_status is None
                and socket_close_code is None
                and completed_value is None
                and outcome_decision is None
                and outcome_trace is None
            ):
                incomplete_outcomes += 1
                if outcome_snapshot == "PENDING_SELF_EXPORT":
                    if not (
                        page_number == 1
                        and record_number == 1
                        and current_cursor is None
                        and record.get("method") == "GET"
                        and record.get("resource") == "/api/v1/security/access-audit"
                        and record.get("decision") == "ALLOW"
                    ):
                        errors.append(f"{record_prefix} has an invalid self-export pending marker")
                    else:
                        self_export_pending_outcomes += 1
                        if self_export_pending_outcomes > 1:
                            errors.append("export contains more than one self-export pending marker")
                elif outcome_snapshot is not None:
                    errors.append(f"{record_prefix} has an unknown outcome snapshot marker")
                    unresolved_incomplete_outcomes += 1
                else:
                    unresolved_incomplete_outcomes += 1
            elif outcome_snapshot is not None:
                errors.append(f"{record_prefix} has an unexpected outcome snapshot marker")
            elif completed_value is None or outcome_decision not in {"ALLOW", "DENY"}:
                errors.append(f"{record_prefix} has a partial outcome event")
            else:
                expected_trace = {
                    "principal": record.get("principal"),
                    "workspace_id": row_workspace,
                    "method": record.get("method"),
                    "resource": record.get("resource"),
                    "policy_version": record.get("policy_version"),
                }
                expected_trace.update(
                    (field, record[field])
                    for field in provenance_fields
                    if field in record
                )
                if not isinstance(outcome_trace, dict):
                    errors.append(f"{record_prefix} has no outcome attribution trace")
                else:
                    for field in provenance_fields:
                        if field in outcome_trace and field not in record:
                            errors.append(
                                f"{record_prefix} outcome has unpaired {field}"
                            )
                    for field, expected_value in expected_trace.items():
                        if outcome_trace.get(field) != expected_value:
                            errors.append(f"{record_prefix} outcome {field} differs from its attempt")
                is_http_outcome = (
                    isinstance(response_status, int)
                    and not isinstance(response_status, bool)
                    and 100 <= response_status <= 599
                    and socket_close_code is None
                )
                is_websocket_outcome = (
                    response_status is None
                    and isinstance(socket_close_code, int)
                    and not isinstance(socket_close_code, bool)
                    and socket_close_code > 0
                )
                if not (is_http_outcome or is_websocket_outcome):
                    errors.append(f"{record_prefix} has an invalid HTTP/WebSocket outcome")
                if record.get("decision") == "DENY" and outcome_decision != "DENY":
                    errors.append(f"{record_prefix} denied attempt has a non-denied outcome")
                if (
                    outcome_decision == "DENY"
                    and is_http_outcome
                    and response_status not in {401, 403, 404}
                ):
                    errors.append(f"{record_prefix} denied HTTP outcome has an unexpected status")
                try:
                    completed = _timestamp(completed_value, "completed_at")
                    if completed < attempted:
                        errors.append(f"{record_prefix} outcome predates its attempt")
                except ValueError as exc:
                    errors.append(f"{record_prefix}: {exc}")

            links = record.get("resource_links")
            if not isinstance(links, list):
                errors.append(f"{record_prefix} resource_links must be an array")
                continue
            idempotency_reserved = record.get("idempotency_reserved")
            if not isinstance(idempotency_reserved, bool):
                errors.append(f"{record_prefix} idempotency_reserved must be a boolean")
            link_keys = set()
            for link in links:
                if not isinstance(link, dict):
                    errors.append(f"{record_prefix} contains an invalid resource link")
                    continue
                key = (link.get("action"), link.get("resource_type"), link.get("resource_id"))
                if not all(isinstance(value, str) and value for value in key):
                    errors.append(f"{record_prefix} contains an incomplete resource link")
                if key in link_keys:
                    errors.append(f"{record_prefix} contains a duplicate resource link")
                link_keys.add(key)
                if link.get("workspace_id") != row_workspace:
                    errors.append(f"{record_prefix} resource link workspace differs")
                if link.get("principal") != record.get("principal"):
                    errors.append(f"{record_prefix} resource link principal differs")
                try:
                    linked_at = _timestamp(link.get("occurred_at"), "resource link occurred_at")
                    if linked_at < attempted:
                        errors.append(f"{record_prefix} resource link predates its attempt")
                    if completed_value is not None and linked_at > _timestamp(completed_value, "completed_at"):
                        errors.append(f"{record_prefix} resource link follows its outcome")
                except ValueError as exc:
                    errors.append(f"{record_prefix}: {exc}")

            # Keep this derivation in parity with the caller-scoped live
            # idempotency-status endpoint. A linked business row proves the
            # transaction boundary, not the intended result or settlement.
            if idempotency_reserved is True:
                outcome_state = (
                    "RECORDED"
                    if response_status is not None
                    else "BUSINESS_LINK_COMMITTED"
                    if links
                    else "INDETERMINATE"
                )
                write_recovery_states.append(
                    {
                        "request_id": request_id,
                        "outcome_state": outcome_state,
                        "resource_links": [
                            {
                                "action": link.get("action"),
                                "resource_type": link.get("resource_type"),
                                "resource_id": link.get("resource_id"),
                            }
                            for link in links
                            if isinstance(link, dict)
                        ],
                    }
                )

        if next_cursor is not None:
            if not page_keys:
                errors.append(f"{prefix} has a continuation cursor but no records")
            elif next_cursor != page_keys[-1]:
                errors.append(f"{prefix} continuation cursor does not match its last record")
            expected_cursor = next_cursor
        else:
            expected_cursor = None
            ended = True

    if not ended:
        errors.append("export ends before the terminal page")
    complete = ended and not errors
    if not complete:
        status = "INVALID"
    elif incomplete_outcomes:
        status = (
            "STRUCTURE_VALID_WITH_SELF_EXPORT_PENDING"
            if self_export_pending_outcomes == 1 and unresolved_incomplete_outcomes == 0
            else "STRUCTURE_VALID_WITH_OPEN_OUTCOMES"
        )
    else:
        status = "STRUCTURE_VALID"
    return {
        "format": "computecredit-access-audit-export-verification/1",
        "status": status,
        "page_count": len(pages),
        "record_count": len(request_ids),
        "write_recovery_states": write_recovery_states,
        "write_recovery_state_counts": {
            state: sum(
                entry["outcome_state"] == state
                for entry in write_recovery_states
            )
            for state in ("RECORDED", "BUSINESS_LINK_COMMITTED", "INDETERMINATE")
        },
        "incomplete_outcome_count": incomplete_outcomes,
        "self_export_pending_outcome_count": self_export_pending_outcomes,
        "unresolved_incomplete_outcome_count": unresolved_incomplete_outcomes,
        "outcome_coverage": (
            "COMPLETE" if incomplete_outcomes == 0
            else "COMPLETE_EXCEPT_SELF_EXPORT" if self_export_pending_outcomes == 1 and unresolved_incomplete_outcomes == 0 and not errors
            else "INCOMPLETE"
        ),
        "workspace_id": workspace_id,
        "errors": errors,
        "source_authenticity": "NOT_ESTABLISHED",
        "export_omission_detection": "NOT_ESTABLISHED",
        "institutional_acceptance": False,
        "scope": "PAGINATION_AND_CROSS_RECORD_STRUCTURE_ONLY; DOES_NOT_AUTHENTICATE_SOURCE_OR_PROVE_NO_OMISSION",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", type=Path, help="JSON object with a pages array captured from the audit endpoint")
    parser.add_argument("--workspace-id", help="expected configured workspace reference")
    args = parser.parse_args(argv)
    input_sha256 = None
    input_bytes = None
    try:
        raw = args.pages.read_bytes()
        input_sha256 = sha256(raw).hexdigest()
        input_bytes = len(raw)
        document = strict_json_loads(raw.decode("utf-8"))
        if not isinstance(document, dict) or set(document) != {"pages"}:
            raise ValueError("input must be a JSON object containing only a pages array")
        report = verify_pages(document["pages"], expected_workspace_id=args.workspace_id)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        report = {
            "format": "computecredit-access-audit-export-verification/1",
            "status": "INVALID",
            "errors": [str(exc)],
            "record_count": 0,
            "source_authenticity": "NOT_ESTABLISHED",
            "institutional_acceptance": False,
        }
    if input_sha256 is not None:
        report["input_sha256"] = input_sha256
        report["input_bytes"] = input_bytes
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] in {"STRUCTURE_VALID", "STRUCTURE_VALID_WITH_SELF_EXPORT_PENDING"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
