from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest


def facility(client):
    r = client.post(
        "/api/v1/deals",
        json=dict(
            name="Capacity test",
            principal=1000,
            annual_revenue=1000,
            tenor_months=12,
            rate=0.1,
        ),
    )
    assert r.status_code == 201
    return "/api/v1/deals/" + r.json()["id"]


def opening():
    return dict(
        as_of="2020-01-01",
        commitment_cents=10000,
        outstanding_cents=2000,
        external_reserved_cents=1000,
        encumbered_racks=["PRIOR"],
        source="Opening ledger p. 4",
    )


def test_new_deal_can_be_sealed_immediately(client):
    created = client.post(
        "/api/v1/deals",
        json=dict(
            name="Immediate seal",
            principal=1000,
            annual_revenue=1000,
            tenor_months=12,
            rate=0.1,
        ),
    )
    assert created.status_code == 201
    deal_id = created.json()["id"]

    assert client.get(f"/api/v1/deals/{deal_id}").status_code == 200
    sealed = client.post(f"/api/v1/deals/{deal_id}/facility-files", json={})
    assert sealed.status_code == 201


def draw(client, base, ref, racks):
    for rack, amount in racks:
        for kind, fact in [
            ("signed_order", "2020-03-01"),
            ("shipment", "2020-01-02"),
            ("site_schedule", "2020-02-15"),
        ]:
            body = dict(
                kind=kind,
                rack=rack,
                order="ORDER",
                fact_date=fact,
                issued_on="2020-01-02",
                available_on="2020-01-02",
                text="fact " + fact,
                excerpt=fact,
                title=kind,
                issuer="Issuer",
            )
            if kind == "signed_order":
                body["milestone"] = "shipment"
            assert client.post(base + "/draw-evidence", json=body).status_code == 201
    r = client.post(
        base + "/draws",
        json=dict(
            reference=ref,
            as_of="2020-02-01",
            racks=[dict(rack=k, order="ORDER", requested_cents=v) for k, v in racks],
        ),
    )
    assert r.status_code == 201
    return base + "/draws/" + r.json()["id"] + "/authorization"


def instruction(p, hold=False):
    return dict(
        preview_hash=p["preview_hash"],
        hold_all=hold,
        rationale="Verified source and opening ledger.",
    )


def test_opening_allocation_retries_and_history(client):
    base = facility(client)
    url = draw(client, base, "One", [("prior", 100), ("BIG", 7100), ("FIT", 7000)])
    assert client.get(url).json()["status"] == "unconfigured"
    assert (
        client.post(
            base + "/facility-opening", json=dict(opening(), outstanding_cents=12000)
        ).status_code
        == 422
    )
    assert client.post(base + "/facility-opening", json=opening()).status_code == 201
    assert (
        client.post(
            base + "/facility-opening", json=dict(opening(), commitment_cents=9999)
        ).status_code
        == 409
    )
    p = client.get(url).json()
    assert [l["approved_cents"] for l in p["racks"]] == [0, 0, 7000]
    cmd = instruction(p)
    record = client.post(url, json=cmd).json()
    assert (
        record["approved_cents"],
        record["held_cents"],
        record["available_after_cents"],
    ) == (7000, 7200, 0)
    assert client.post(url, json=cmd).json() == record == client.get(url).json()
    assert client.post(url, json=dict(cmd, hold_all=True)).status_code == 409
    later = draw(client, base, "Two", [("fit", 7000)])
    current = client.get(later).json()
    assert "already encumbered" in current["racks"][0]["reason"]
    assert current["prior_reserved_cents"] == 7000
    assert client.get(url).json() == record
    assert client.get(url.replace(base, facility(client))).status_code == 404


@pytest.mark.parametrize("same_review", [False, True])
def test_simultaneous_officers_cannot_double_reserve(client, same_review):
    base = facility(client)
    client.post(base + "/facility-opening", json=opening()).raise_for_status()
    a = draw(client, base, "A", [("A", 5000)])
    b = a if same_review else draw(client, base, "B", [("B", 5000)])
    barrier = Barrier(2)

    def submit(item):
        url, cmd = item
        barrier.wait(timeout=10)
        return client.post(url, json=cmd)

    cmds = [(url, instruction(client.get(url).json())) for url in (a, b)]
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(submit, cmds))
    assert sorted(r.status_code for r in responses) == (
        [200, 200] if same_review else [200, 409]
    )
    current = client.get(draw(client, base, "C", [("C", 1500)])).json()
    assert current["available_before_cents"] == 2000
    assert current["approved_cents"] == 1500
    if not same_review:
        loser = next(
            url for (url, _), r in zip(cmds, responses) if r.status_code == 409
        )
        assert client.get(loser).json()["approved_cents"] == 0


def test_officer_hold_preserves_capacity(client):
    base = facility(client)
    client.post(base + "/facility-opening", json=opening()).raise_for_status()
    url = draw(client, base, "Hold", [("H", 5701)])
    p = client.get(url).json()
    decision = client.post(url, json=instruction(p, True)).json()
    assert decision["held_cents"] == 5701 and decision["approved_cents"] == 0
    assert decision["available_after_cents"] == 7000
    assert decision["racks"][0]["reason"].startswith("Officer hold")
    retry = client.get(draw(client, base, "Retry", [("H", 5701)])).json()
    assert retry["approved_cents"] == 5701


def reserved_draw(client, policy="revolving"):
    base = facility(client)
    client.post(
        base + "/facility-opening", json=dict(opening(), redraw_policy=policy)
    ).raise_for_status()
    auth = draw(client, base, "Servicing", [("R", 6000), ("HELD", 7100)])
    saved = client.post(auth, json=instruction(client.get(auth).json())).json()
    return base, auth, auth.removesuffix("/authorization") + "/servicing", saved


def post_command(client, url, action, amount, ref):
    return dict(
        version=client.get(url).json()["version"],
        rack="R",
        action=action,
        amount_cents=amount,
        reference=ref,
    )


@pytest.mark.parametrize("policy,restored", [("revolving", 3101), ("non_revolving", 0)])
def test_book_release_repay_and_reuse(client, policy, restored):
    base, auth, url, saved = reserved_draw(client, policy)
    later = draw(client, base, "Fresh review", [("R", 2000)])
    initial = client.get(url).json()
    assert initial["facility"]["available_cents"] == 1000
    cmd = post_command(client, url, "book", 3101, "bank-book")
    receipt = client.post(url, json=cmd).json()
    assert receipt["rack_after"]["reserved_cents"] == 2899
    assert receipt["facility_after"]["available_cents"] == 1000
    assert receipt["facility_after"]["total_outstanding_cents"] == 5101
    assert client.post(url, json=cmd).json() == receipt
    assert client.post(url, json=dict(cmd, amount_cents=4)).status_code == 409
    assert client.post(url, json=dict(cmd, reference="new")).status_code == 409
    for action, amount in [("release", 2900), ("repay", 3102), ("book", 2900)]:
        assert (
            client.post(
                url, json=post_command(client, url, action, amount, "excess")
            ).status_code
            == 409
        )
    for amount in (0, -1, 1.3, True):
        assert client.post(url, json=dict(cmd, amount_cents=amount)).status_code == 422
    assert (
        client.post(
            url,
            json=dict(post_command(client, url, "release", 1, "bad rack"), rack="HELD"),
        ).status_code
        == 422
    )
    assert client.get(url.replace(base, facility(client))).status_code == 404
    released = client.post(
        url, json=post_command(client, url, "release", 2899, "release")
    ).json()
    assert released["facility_after"]["available_cents"] == 3899
    assert client.get(later).json()["approved_cents"] == 0
    paid = client.post(
        url, json=post_command(client, url, "repay", 3101, "principal")
    ).json()
    assert paid["facility_after"]["available_cents"] == 3899 + restored
    assert (
        paid["rack_after"]["reserved_cents"]
        == paid["rack_after"]["outstanding_cents"]
        == 0
    )
    assert paid["facility_after"]["retired_cents"] == 3101 - restored
    fresh = client.get(later).json()
    assert fresh["approved_cents"] == 2000
    assert fresh["available_before_cents"] == paid["facility_after"]["available_cents"]
    assert client.get(url).json()["history"] == [receipt, released, paid]
    assert client.get(auth).json() == saved


@pytest.mark.parametrize("duplicate", [False, True])
def test_competing_servicing_postings(client, duplicate):
    _, _, url, _ = reserved_draw(client)
    first = post_command(client, url, "book", 6000, "booking")
    second = first if duplicate else dict(first, action="release", reference="release")
    barrier = Barrier(2)

    def post(cmd):
        barrier.wait(timeout=10)
        return client.post(url, json=cmd)

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(post, [first, second]))
    assert sorted(r.status_code for r in responses) == (
        [200, 200] if duplicate else [200, 409]
    )
    assert len(client.get(url).json()["history"]) == 1


def test_servicing_events_are_immutable(client):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from apps.api.db import engine

    _, _, url, _ = reserved_draw(client)
    client.post(
        url, json=post_command(client, url, "release", 1, "release")
    ).raise_for_status()

    async def attempt(statement):
        async with engine.begin() as conn:
            await conn.execute(text(statement))

    for statement in [
        "UPDATE servicing_events SET reference=reference",
        "DELETE FROM servicing_events",
    ]:
        with pytest.raises(DBAPIError):
            client.portal.call(attempt, statement)


def test_attestation_cosignatures_are_immutable(client):
    from uuid import uuid4
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from apps.api.db import engine

    target_id = str(uuid4())

    async def exercise():
        async with engine.connect() as conn:
            transaction = await conn.begin()
            await conn.execute(
                text(
                    "INSERT INTO attestation_cosignatures "
                    "(target_type, target_id, digest, signer_role, seq, attestation_json) "
                    "VALUES ('facility_file', :target_id, :digest, 'reviewer', 1, '{}')"
                ),
                {"target_id": target_id, "digest": "a" * 64},
            )
            for statement in [
                "UPDATE attestation_cosignatures SET attestation_json='{}' "
                "WHERE target_id=:target_id",
                "DELETE FROM attestation_cosignatures WHERE target_id=:target_id",
            ]:
                savepoint = await conn.begin_nested()
                with pytest.raises(DBAPIError):
                    await conn.execute(text(statement), {"target_id": target_id})
                await savepoint.rollback()
            await transaction.rollback()

    client.portal.call(exercise)


def test_workspace_assertion_revocations_are_immutable(client):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from apps.api.db import engine

    async def exercise():
        async with engine.connect() as conn:
            transaction = await conn.begin()
            await conn.execute(
                text(
                    "INSERT INTO workspace_assertion_revocations "
                    "(jti_sha256, workspace_id, expires_at, revoked_at, revoked_by, evidence_ref) "
                    "VALUES (:jti, 'synthetic-workspace', CURRENT_TIMESTAMP, "
                    "CURRENT_TIMESTAMP, 'synthetic-operator', 'synthetic:approval')"
                ),
                {"jti": "a" * 64},
            )
            for statement in [
                "UPDATE workspace_assertion_revocations SET evidence_ref='changed' "
                "WHERE jti_sha256=:jti",
                "DELETE FROM workspace_assertion_revocations WHERE jti_sha256=:jti",
            ]:
                savepoint = await conn.begin_nested()
                with pytest.raises(DBAPIError):
                    await conn.execute(text(statement), {"jti": "a" * 64})
                await savepoint.rollback()
            await transaction.rollback()

    client.portal.call(exercise)


def test_draw_disbursement_statement_is_immutable_and_offline_replayable(client, monkeypatch):
    from copy import deepcopy
    import hashlib
    from apps.api.draws import canonical
    from packages.reviewer.verify import verify
    import json
    import hashlib
    from datetime import datetime, timezone
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from packages.servicing.disbursement_authorization import (
        TRUST_FORMAT,
        MANIFEST_FORMAT,
        authorization_statement,
        canonical_json,
    )

    base, authorization, servicing_url, saved = reserved_draw(client)
    review_id = authorization.split("/draws/")[1].split("/")[0]
    book = client.post(
        servicing_url,
        json=post_command(client, servicing_url, "book", 1000, "synthetic-book-01"),
    )
    assert book.status_code == 200
    statement_url = f"{base}/draws/{review_id}/disbursement-statements"
    csv_text = (
        "line_reference,payment_reference,instruction_reference,payment_amount_cents,posting_reference,rack,allocated_cents,paid_at\n"
        "line-001,wire-001,SYNTHETIC-FUNDING-INSTRUCTION-001,1000,synthetic-book-01,R,1000,2026-12-01T12:00:00Z\n"
    )
    private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    key_id = hashlib.sha256(public_key).hexdigest()[:16]
    deal_id = base.rsplit("/", 1)[1]
    manifest = {
        "format": MANIFEST_FORMAT,
        "evidence_classification": "PARTNER_AUTHORIZED",
        "facility_reference": deal_id,
        "source_system": "SYNTHETIC-BORROWER-BANK",
        "source_snapshot_sha256": hashlib.sha256(csv_text.encode()).hexdigest(),
        "snapshot_at": datetime(2026, 12, 1, 12, tzinfo=timezone.utc).isoformat(),
        "statement_reference": "SYNTHETIC-BANK-STATEMENT-001",
        "statement_csv_sha256": hashlib.sha256(csv_text.encode()).hexdigest(),
        "authorization_reference": "SYNTHETIC-AUTHORIZATION-001",
        "authorization_sha256": "a" * 64,
        "authorization_claims": {
            "authorization_reference": "SYNTHETIC-AUTHORIZATION-001",
            "grantor_reference": "SYNTHETIC-BANK-ENTITY",
            "recipient_reference": "SYNTHETIC-LENDER-ENTITY",
            "facility_reference": deal_id,
            "source_system": "SYNTHETIC-BORROWER-BANK",
            "effective_on": "2026-11-01",
            "valid_until": "2027-01-01",
            "permitted_uses": ["draw_disbursement_reconciliation"],
        },
        "authorization_attestation": {
            "key_id": key_id,
            "signer_reference": "synthetic-bank-exporter",
            "signature": "0" * 128,
        },
    }
    manifest["authorization_attestation"]["signature"] = private_key.sign(
        canonical_json(authorization_statement(manifest))
    ).hex()
    trust_bundle = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": key_id,
            "signer_reference": "synthetic-bank-exporter",
            "source_system": "SYNTHETIC-BORROWER-BANK",
            "public_key_hex": public_key.hex(),
            "status": "active",
        }],
    }
    trust_bundle_sha256 = hashlib.sha256(
        json.dumps(trust_bundle, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    authorized_decision = client.get(f"{base}/draws/{review_id}/authorization").json()
    from packages.servicing.funding_instruction import instruction_statement
    funding_instruction = {
        "format": "computecredit-lender-funding-instruction/1",
        "evidence_classification": "PARTNER_AUTHORIZED",
        "facility_reference": deal_id,
        "review_reference": review_id,
        "source_system": "SYNTHETIC-BORROWER-BANK",
        "instruction_reference": "SYNTHETIC-FUNDING-INSTRUCTION-001",
        "issued_at": "2026-12-01T12:00:00Z",
        "currency": "USD",
        "amount_cents": authorized_decision["approved_cents"],
        "authorization_sha256": hashlib.sha256(canonical(authorized_decision)).hexdigest(),
        "allocations": [
            {"rack": row["rack"], "amount_cents": row["approved_cents"]}
            for row in authorized_decision["racks"] if row["approved_cents"] > 0
        ],
        "attestation": {
            "key_id": key_id, "signer_reference": "synthetic-bank-exporter", "signature": "0" * 128,
        },
    }
    funding_instruction["attestation"]["signature"] = private_key.sign(
        canonical_json(instruction_statement(funding_instruction))
    ).hex()
    body = {
        "statement_reference": "SYNTHETIC-BANK-STATEMENT-001",
        "source_identity": "SYNTHETIC-BORROWER-BANK",
        "source_authority": "SYNTHETIC-TEST-FIXTURE",
        "csv_text": csv_text,
        "authorization_manifest": manifest,
    }
    monkeypatch.setenv(
        "CUSTODIANS",
        json.dumps({
            "synthetic-settlement": "settlement-token",
            "synthetic-second-officer": "second-settlement-token",
        }),
    )
    headers = {"Authorization": "Bearer settlement-token"}
    instruction_url = f"{base}/draws/{review_id}/funding-instructions"
    imported_instruction = client.post(
        instruction_url, headers=headers, json={"instruction": funding_instruction}
    )
    assert imported_instruction.status_code == 201, imported_instruction.text
    assert client.post(
        instruction_url, headers=headers, json={"instruction": funding_instruction}
    ).json() == imported_instruction.json()
    changed_instruction = deepcopy(funding_instruction)
    changed_instruction["amount_cents"] += 1
    assert client.post(
        instruction_url, headers=headers, json={"instruction": changed_instruction}
    ).status_code == 422
    imported = client.post(statement_url, headers=headers, json=body)
    assert imported.status_code == 201, imported.text
    result = imported.json()
    assert result["source_sha256"] == hashlib.sha256(csv_text.encode()).hexdigest()
    assert result["reconciliation"]["status"] == "FUNDING_INSTRUCTION_PARTIALLY_RECONCILED_UNVERIFIED"
    assert result["reconciliation"]["booked_cents"] == 1000
    assert result["reconciliation"]["funding_instruction_reconciliations"][0]["status"] == "UNDERFUNDED"
    assert result["scope"] == (
        "DECLARED_SOURCE_AND_ALLOCATION_CLAIMS; SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_ESTABLISHED"
    )
    assert client.post(statement_url, headers=headers, json=body).json() == result
    listed_statement = client.get(statement_url).json()["statements"][0]
    assert {key: listed_statement[key] for key in result} == result
    assert client.post(
        statement_url,
        headers=headers,
        json={**body, "csv_text": csv_text.replace("synthetic-book-01,R,1000", "synthetic-book-01,R,999")},
    ).status_code == 422
    assert client.post(
        statement_url,
        headers=headers,
        json={
            **{key: value for key, value in body.items() if key != "authorization_manifest"},
            "csv_text": csv_text.replace("synthetic-book-01,R,1000", "synthetic-book-01,R,999"),
        },
    ).status_code == 409

    file_id = client.post(base + "/facility-files", json={}).json()["id"]
    package = client.get(base + "/facility-files/" + file_id).json()
    assert package["record"]["draw_funding_instructions"][0]["instruction"] == funding_instruction
    assert package["record"]["draw_disbursement_statements"][0]["review_id"] == review_id
    assert package["record"]["draw_disbursement_statements"][0]["authorization_manifest"] == manifest
    unchecked = verify(package)["draw_disbursement_statement_checks"]
    assert unchecked[0]["source_authorization_status"] == "SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED"
    offline_verification = verify(
        package,
        disbursement_authorization_trust_bundle=trust_bundle,
        disbursement_authorization_trust_bundle_sha256=trust_bundle_sha256,
    )
    assert offline_verification["draw_funding_instruction_checks"][0]["source_authorization_status"].startswith(
        "FUNDING_INSTRUCTION_SIGNATURE_VERIFIED"
    )
    tampered_instruction_package = deepcopy(package)
    tampered_instruction_package["record"]["draw_funding_instructions"][0]["instruction"]["allocations"][0]["amount_cents"] += 1
    tampered_instruction_package["sha256"] = hashlib.sha256(
        canonical(tampered_instruction_package["record"])
    ).hexdigest()
    with pytest.raises(ValueError, match="funding instruction"):
        verify(tampered_instruction_package)
    checks = offline_verification["draw_disbursement_statement_checks"]
    assert checks == [
        {
            "statement_reference": "SYNTHETIC-BANK-STATEMENT-001",
            "review_id": review_id,
            "source_sha256": result["source_sha256"],
        "status": "FUNDING_INSTRUCTION_PARTIALLY_RECONCILED_UNVERIFIED",
            "booked_cents": 1000,
            "allocated_cents": 1000,
            "exception_count": 0,
            "source_authorization_status": "AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED",
            "source_authorization_verification": {
                "signer_reference": "synthetic-bank-exporter",
                "key_id": key_id,
                "trust_bundle_sha256": trust_bundle_sha256,
                "statement_sha256": hashlib.sha256(canonical_json(authorization_statement(manifest))).hexdigest(),
                "status": "AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED",
            },
            "replay_basis_sha256": checks[0]["replay_basis_sha256"],
            "reconciliation_sha256": checks[0]["reconciliation_sha256"],
            "scope": result["reconciliation"]["scope"],
        }
    ]
    listed = listed_statement
    assert listed["replay_commitment"] == {
        "replay_basis_sha256": checks[0]["replay_basis_sha256"],
        "reconciliation_sha256": checks[0]["reconciliation_sha256"],
    }
    replay_url = f"{statement_url}/{result['id']}/replay-review"
    replay_body = {
        "replay_basis_sha256": checks[0]["replay_basis_sha256"],
        "reconciliation_sha256": checks[0]["reconciliation_sha256"],
        "offline_report_sha256": hashlib.sha256(canonical(offline_verification)).hexdigest(),
        "trust_bundle_sha256": trust_bundle_sha256,
        "source_authorization_status": checks[0]["source_authorization_status"],
        "decision": "confirmed",
        "rationale": "Synthetic second officer reproduced the statement reconciliation offline.",
    }
    assert client.post(replay_url, headers=headers, json=replay_body).status_code == 403
    wrong_commitment = {**replay_body, "reconciliation_sha256": "0" * 64}
    assert client.post(
        replay_url,
        headers={"Authorization": "Bearer second-settlement-token"},
        json=wrong_commitment,
    ).status_code == 409
    replayed = client.post(
        replay_url,
        headers={"Authorization": "Bearer second-settlement-token"},
        json=replay_body,
    )
    assert replayed.status_code == 201, replayed.text
    assert replayed.json()["verified_by"] == "synthetic-second-officer"
    assert client.post(
        replay_url,
        headers={"Authorization": "Bearer second-settlement-token"},
        json=replay_body,
    ).json() == replayed.json()
    assert client.post(
        replay_url,
        headers={"Authorization": "Bearer second-settlement-token"},
        json={**replay_body, "decision": "disputed"},
    ).status_code == 409

    reviewed_file_id = client.post(base + "/facility-files", json={}).json()["id"]
    reviewed_package = client.get(base + "/facility-files/" + reviewed_file_id).json()
    replayed_offline = verify(
        reviewed_package,
        disbursement_authorization_trust_bundle=trust_bundle,
        disbursement_authorization_trust_bundle_sha256=trust_bundle_sha256,
    )
    assert replayed_offline["draw_disbursement_replay_review_checks"] == [
        {
            "statement_reference": "SYNTHETIC-BANK-STATEMENT-001",
            "reviewer": "synthetic-second-officer",
            "decision": "confirmed",
            "offline_report_sha256": replay_body["offline_report_sha256"],
            "replay_basis_sha256": checks[0]["replay_basis_sha256"],
            "reconciliation_sha256": checks[0]["reconciliation_sha256"],
            "source_authorization_status_claim": checks[0]["source_authorization_status"],
            "review_attestation_status": "UNSIGNED_REVIEWER_CLAIM",
            "scope": replayed.json()["scope"],
        }
    ]

    tampered = deepcopy(package)
    tampered["record"]["draw_disbursement_statements"][0]["reconciliation"]["status"] = "EXCEPTIONS_REMAIN"
    tampered["sha256"] = hashlib.sha256(canonical(tampered["record"])).hexdigest()
    with pytest.raises(ValueError, match="reconciliation differs"):
        verify(tampered)

    bad_signature = deepcopy(package)
    bad_signature["record"]["draw_disbursement_statements"][0]["authorization_manifest"]["authorization_attestation"]["signature"] = "0" * 128
    bad_signature["sha256"] = hashlib.sha256(canonical(bad_signature["record"])).hexdigest()
    with pytest.raises(ValueError, match="authorization signature is invalid"):
        verify(
            bad_signature,
            disbursement_authorization_trust_bundle=trust_bundle,
            disbursement_authorization_trust_bundle_sha256=trust_bundle_sha256,
        )


def test_draw_disbursement_statements_are_database_immutable(client, monkeypatch):
    import json
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from apps.api.db import engine

    base, authorization, servicing_url, _ = reserved_draw(client)
    review_id = authorization.split("/draws/")[1].split("/")[0]
    client.post(
        servicing_url,
        json=post_command(client, servicing_url, "book", 1000, "synthetic-book-immutable"),
    ).raise_for_status()
    statement_url = f"{base}/draws/{review_id}/disbursement-statements"
    csv_text = (
        "line_reference,payment_reference,payment_amount_cents,posting_reference,rack,allocated_cents,paid_at\n"
        "line-001,wire-001,1000,synthetic-book-immutable,R,1000,2026-12-01T12:00:00Z\n"
    )
    monkeypatch.setenv("CUSTODIANS", json.dumps({"synthetic-settlement": "settlement-token"}))
    client.post(statement_url, headers={"Authorization": "Bearer settlement-token"}, json={
        "statement_reference": "SYNTHETIC-IMMUTABLE-STATEMENT",
        "source_identity": "SYNTHETIC-BANK",
        "source_authority": "SYNTHETIC-FIXTURE",
        "csv_text": csv_text,
    }).raise_for_status()

    async def attempt(statement):
        async with engine.begin() as conn:
            await conn.execute(text(statement))

    for statement in [
        "UPDATE draw_disbursement_statements SET statement_reference=statement_reference",
        "DELETE FROM draw_disbursement_statements",
    ]:
        with pytest.raises(DBAPIError):
            client.portal.call(attempt, statement)


def test_servicing_receipt_reviews_are_immutable(client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from hashlib import sha256
    import json
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from apps.api.db import engine
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from packages.servicing.receipt_attestation import ATTESTATION_FORMAT, canonical_json

    monkeypatch.setenv("CUSTODIANS", json.dumps({"reviewer": "review-token"}))
    base, _, url, _ = reserved_draw(client)
    client.post(url, json=post_command(client, url, "book", 1000, "book-review")).raise_for_status()
    client.post(url, json=post_command(client, url, "repay", 500, "repay-review")).raise_for_status()
    settled_at = (datetime.now(timezone.utc) - timedelta(days=1)).replace(microsecond=0)
    evidence_hash = sha256(b"synthetic receipt").hexdigest()
    source_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public_key = source_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    statement = {
        "format": ATTESTATION_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "facility_reference": base.rsplit("/", 1)[-1],
        "posting_reference": "repay-review",
        "receipt_reference": "receipt-review",
        "source_system": "synthetic source",
        "source_authority": "synthetic test",
        "amount_cents": 500,
        "currency": "USD",
        "settled_at": settled_at.isoformat().replace("+00:00", "Z"),
        "evidence_sha256": evidence_hash,
    }
    source_attestation = {
        **statement,
        "attestation": {
            "key_id": sha256(public_key).hexdigest()[:16],
            "signer_reference": "synthetic receipt signer",
            "signature": source_key.sign(canonical_json(statement)).hex(),
        },
    }
    response = client.post(
        f"{base}/servicing/repay-review/verify-receipt",
        headers={"Authorization": "Bearer review-token"},
        json={
            "receipt_reference": "receipt-review",
            "source_identity": "synthetic source",
            "source_authority": "synthetic test",
            "evidence_sha256": evidence_hash,
            "settled_at": settled_at.isoformat(),
            "amount_cents": 500,
            "source_attestation": source_attestation,
        },
    )
    assert response.status_code == 201, response.text
    servicing_state = client.get(url)
    assert servicing_state.status_code == 200, servicing_state.text
    reviewed_posting = next(
        item
        for item in servicing_state.json()["history"]
        if item["reference"] == "repay-review"
    )
    assert reviewed_posting["receipt_review"]["receipt_reference"] == "receipt-review"
    assert reviewed_posting["receipt_review"]["source_attestation_status"] == (
        "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED"
    )
    assert reviewed_posting["receipt_review"]["source_attestation"] == source_attestation

    monkeypatch.setenv(
        "CUSTODIANS",
        json.dumps({"reviewer": "review-token", "disputing-officer": "dispute-token"}),
    )
    dispute_response = client.post(
        f"{base}/servicing/repay-review/receipt-review-events",
        headers={"Authorization": "Bearer dispute-token"},
        json={
            "action": "dispute",
            "reason": "Synthetic rehearsal: source key was reported revoked after initial review.",
            "disputed_fields": ["source_attestation", "settlement"],
        },
    )
    assert dispute_response.status_code == 201, dispute_response.text
    assert dispute_response.json()["status"] == "RECEIPT_DISPUTED_NOT_COLLECTIBLE"
    disputed_posting = next(
        item
        for item in client.get(url).json()["history"]
        if item["reference"] == "repay-review"
    )
    assert disputed_posting["receipt_review_history"][0]["reason"].startswith("Synthetic rehearsal")
    assert disputed_posting["receipt_review_history"][0]["sequence"] == 1
    amended_digest = sha256(b"synthetic corrected receipt").hexdigest()
    amended_statement = {
        **statement,
        "receipt_reference": "receipt-review-amended",
        "evidence_sha256": amended_digest,
    }
    amended_attestation = {
        **amended_statement,
        "attestation": {
            "key_id": sha256(public_key).hexdigest()[:16],
            "signer_reference": "synthetic receipt signer",
            "signature": source_key.sign(canonical_json(amended_statement)).hex(),
        },
    }
    monkeypatch.setenv(
        "CUSTODIANS",
        json.dumps({
            "reviewer": "review-token",
            "disputing-officer": "dispute-token",
            "amending-officer": "amend-token",
        }),
    )
    amendment_response = client.post(
        f"{base}/servicing/repay-review/receipt-review-events",
        headers={"Authorization": "Bearer amend-token"},
        json={
            "action": "amend",
            "reason": "Synthetic rehearsal: corrected source receipt replaces the disputed reference.",
            "receipt": {
                "receipt_reference": "receipt-review-amended",
                "source_identity": "synthetic source",
                "source_authority": "synthetic test",
                "evidence_sha256": amended_digest,
                "settled_at": settled_at.isoformat(),
                "amount_cents": 500,
                "source_attestation": amended_attestation,
            },
        },
    )
    assert amendment_response.status_code == 201, amendment_response.text
    assert amendment_response.json()["replacement_review"]["receipt_reference"] == (
        "receipt-review-amended"
    )
    amended_posting = next(
        item
        for item in client.get(url).json()["history"]
        if item["reference"] == "repay-review"
    )
    assert [event["action"] for event in amended_posting["receipt_review_history"]] == [
        "dispute", "amend"
    ]
    assert amended_posting["receipt_review_history"][1]["sequence"] == 2
    monkeypatch.setenv("CUSTODIANS", json.dumps({"reviewer": "review-token"}))

    async def attempt(statement):
        async with engine.begin() as conn:
            await conn.execute(text(statement))

    for statement in [
        "UPDATE servicing_receipt_reviews SET receipt_reference=receipt_reference",
        "DELETE FROM servicing_receipt_reviews",
        "UPDATE servicing_receipt_review_events SET sequence=sequence",
        "DELETE FROM servicing_receipt_review_events",
    ]:
        with pytest.raises(DBAPIError):
            client.portal.call(attempt, statement)


def test_legacy_opening_and_two_racks(client):
    from apps.api.db import FacilityOpening, Session

    base = facility(client)

    async def insert_old_opening():
        async with Session.begin() as session:
            session.add(
                FacilityOpening(
                    id=base.split("/")[-1],
                    data=dict(opening(), recorded_by="original officer"),
                )
            )

    client.portal.call(insert_old_opening)
    assert client.post(base + "/facility-opening", json=opening()).status_code == 201
    auth = draw(client, base, "Two reserved racks", [("R", 3500), ("S", 3000)])
    client.post(auth, json=instruction(client.get(auth).json())).raise_for_status()
    url = auth.removesuffix("/authorization") + "/servicing"
    assert client.get(url).json()["redraw_policy"] == "non_revolving"
    client.post(
        url, json=post_command(client, url, "book", 2000, "r-book")
    ).raise_for_status()
    client.post(
        url, json=post_command(client, url, "repay", 1500, "r-repay")
    ).raise_for_status()
    state = client.get(url).json()
    assert state["facility"]["available_cents"] == 500
    assert state["facility"]["retired_cents"] == 1500
    assert state["racks"][1] == dict(
        rack="S", reserved_cents=3000, outstanding_cents=0, repaid_cents=0
    )
    assert (
        client.post(
            url, json=dict(post_command(client, url, "repay", 1, "s-repay"), rack="S")
        ).status_code
        == 409
    )
