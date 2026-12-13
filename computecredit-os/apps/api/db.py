import os
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    LargeBinary,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import DeclarativeBase

def build_engine_options(
    database_url: str | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    """Build SQLAlchemy async engine options with PostgreSQL pool tuning."""
    environ = env if env is not None else os.environ
    url = database_url or environ.get("DATABASE_URL", "sqlite+aiosqlite:///./computecredit.db")
    options: dict = {"pool_pre_ping": True}
    if environ.get("COMPUTECREDIT_TESTING") == "1":
        # TestClient creates a short-lived event loop per isolated client. Never
        # retain async driver connections across those loops in the test harness.
        options["poolclass"] = NullPool
        return options
    if not url.startswith("sqlite"):
        options["pool_size"] = max(1, int(environ.get("DATABASE_POOL_SIZE", "10")))
        options["max_overflow"] = max(0, int(environ.get("DATABASE_MAX_OVERFLOW", "20")))
        options["pool_timeout"] = max(1, int(environ.get("DATABASE_POOL_TIMEOUT", "30")))
        options["pool_recycle"] = max(60, int(environ.get("DATABASE_POOL_RECYCLE", "1800")))
    return options


DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///./computecredit.db")
engine_options = build_engine_options(DATABASE_URL)
engine = create_async_engine(DATABASE_URL, **engine_options)
Session = async_sessionmaker(engine, expire_on_commit=False)


def utc():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Record(Base):
    __abstract__ = True
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    data = Column(JSON, nullable=False, default=dict)


class Deal(Record):
    __tablename__ = "deals"
    name = Column(String(160), nullable=False)


class Linked(Record):
    __abstract__ = True
    deal_id = Column(ForeignKey("deals.id"), index=True, nullable=False)


class Offtake(Linked):
    __tablename__ = "offtake_contracts"


class DrawEvidence(Linked):
    __tablename__ = "draw_evidence"
    rack = Column(String(100), nullable=False)
    order_ref = Column(String(100), nullable=False)
    available_on = Column(Date, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc)


class DrawReview(Linked):
    __tablename__ = "draw_reviews"
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc)


class DrawReplaySession(Linked):
    __tablename__ = "draw_replay_sessions"
    review_id = Column(ForeignKey("draw_reviews.id"), nullable=False, index=True)
    reviewer = Column(String(128), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utc)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (UniqueConstraint("review_id", "reviewer"),)


class DrawReplayReview(Linked):
    __tablename__ = "draw_replay_reviews"
    review_id = Column(ForeignKey("draw_reviews.id"), nullable=False, index=True)
    reviewer = Column(String(128), nullable=False)
    session_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (UniqueConstraint("review_id", "reviewer"),)


class FacilityStatement(Linked):
    __tablename__ = "facility_statements"
    reference = Column(String(160), nullable=False)
    exception_count = Column(Integer, nullable=False)
    __table_args__ = (UniqueConstraint("deal_id", "reference"),)


class StatementDisposition(Linked):
    __tablename__ = "statement_dispositions"
    statement_id = Column(ForeignKey("facility_statements.id"), nullable=False)
    case_id = Column(ForeignKey("recovery_cases.id"), nullable=True)


class HoldPlan(Linked):
    __tablename__ = "hold_plans"
    id = Column(ForeignKey("draw_authorizations.id"), primary_key=True)


class OpeningRelease(Linked):
    __tablename__ = "opening_releases"
    rack_key = Column(String, nullable=False)
    __table_args__ = (UniqueConstraint("deal_id", "rack_key"),)


class FacilityFile(Linked):
    __tablename__ = "facility_files"


class ServicingEvent(Record):
    __tablename__ = "servicing_events"
    deal_id = Column(ForeignKey("deals.id"), nullable=False)
    review_id = Column(ForeignKey("draw_authorizations.id"), nullable=False)
    reference = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("deal_id", "reference", name="uq_servicing_reference"),
    )


class DrawDisbursementStatement(Record):
    __tablename__ = "draw_disbursement_statements"
    deal_id = Column(ForeignKey("deals.id"), nullable=False, index=True)
    review_id = Column(ForeignKey("draw_authorizations.id"), nullable=False, index=True)
    statement_reference = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "deal_id",
            "review_id",
            "statement_reference",
            name="uq_draw_disbursement_statement_reference",
        ),
    )


class DrawDisbursementReplayReview(Record):
    __tablename__ = "draw_disbursement_replay_reviews"
    deal_id = Column(ForeignKey("deals.id"), nullable=False, index=True)
    review_id = Column(ForeignKey("draw_authorizations.id"), nullable=False, index=True)
    statement_id = Column(
        ForeignKey("draw_disbursement_statements.id"), nullable=False, index=True
    )
    reviewer = Column(String(128), nullable=False)
    __table_args__ = (
        UniqueConstraint("statement_id", name="uq_draw_disbursement_replay_review_statement"),
    )


class DrawFundingInstruction(Record):
    __tablename__ = "draw_funding_instructions"
    deal_id = Column(ForeignKey("deals.id"), nullable=False, index=True)
    review_id = Column(ForeignKey("draw_authorizations.id"), nullable=False, index=True)
    instruction_reference = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("deal_id", "review_id", "instruction_reference", name="uq_draw_funding_instruction_ref"),
    )


class ServicingReceiptReview(Record):
    __tablename__ = "servicing_receipt_reviews"
    deal_id = Column(ForeignKey("deals.id"), nullable=False, index=True)
    posting_reference = Column(String(160), nullable=False)
    receipt_reference = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("deal_id", "posting_reference", name="uq_servicing_receipt_posting"),
        UniqueConstraint("deal_id", "receipt_reference", name="uq_servicing_receipt_reference"),
    )


class ServicingReceiptReviewEvent(Record):
    __tablename__ = "servicing_receipt_review_events"
    deal_id = Column(ForeignKey("deals.id"), nullable=False, index=True)
    posting_reference = Column(String(160), nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    event_sha256 = Column(String(64), nullable=False)
    __table_args__ = (
        UniqueConstraint("deal_id", "posting_reference", "sequence", name="uq_servicing_receipt_review_event_sequence"),
        UniqueConstraint("deal_id", "event_sha256", name="uq_servicing_receipt_review_event_hash"),
    )


class FacilityOpening(Record):
    __tablename__ = "facility_openings"
    id = Column(ForeignKey("deals.id"), primary_key=True)


class DrawAuthorization(Record):
    __tablename__ = "draw_authorizations"
    id = Column(ForeignKey("draw_reviews.id"), primary_key=True)
    deal_id = Column(ForeignKey("deals.id"), index=True, nullable=False)


class Colo(Linked):
    __tablename__ = "colocation_licenses"


class Bom(Linked):
    __tablename__ = "bom_items"


class Asset(Linked):
    __tablename__ = "gpu_assets"
    serial = Column(String, unique=True, nullable=False)


class Policy(Linked):
    __tablename__ = "insurance_policies"


class Document(Linked):
    __tablename__ = "documents"
    digest = Column(String(64), nullable=False)
    kind = Column(String, nullable=False)
    __table_args__ = (UniqueConstraint("deal_id", "kind", "digest"),)


class Telemetry(Linked):
    __tablename__ = "cluster_telemetry"
    ts = Column(DateTime(timezone=True), nullable=False, index=True, default=utc)
    utilization = Column(Float, nullable=False)
    source_observation_id = Column(String(160), nullable=True)
    __table_args__ = (
        Index(
            "uq_cluster_telemetry_deal_source_observation_id",
            "deal_id",
            "source_observation_id",
            unique=True,
        ),
    )


class Invoice(Linked):
    __tablename__ = "ar_invoice_ledger"
    ts = Column(DateTime(timezone=True), nullable=False, index=True, default=utc)
    days_to_pay = Column(Integer, nullable=False)


class Case(Linked):
    __tablename__ = "recovery_cases"
    trigger = Column(String, nullable=False)
    opened = Column(DateTime(timezone=True), nullable=False, default=utc)
    step = Column(Integer, nullable=False, default=0)
    released = Column(Boolean, nullable=False, default=False)


class RecoveryDisposition(Linked):
    __tablename__ = "recovery_dispositions"
    case_id = Column(ForeignKey("recovery_cases.id"), nullable=False, unique=True)
    reference = Column(String(160), nullable=False)


class RecoverySaleObservation(Linked):
    __tablename__ = "recovery_sale_observations"
    permission_sha256 = Column(String(64), nullable=True, index=True)
    disposition_id = Column(
        ForeignKey("recovery_dispositions.id"), nullable=False
    )
    sku = Column(String(50), nullable=False)
    participant = Column(String(128), nullable=False)
    sale_day = Column(Date, nullable=False)
    quantity = Column(Integer, nullable=False)
    proceeds_cents = Column(BigInteger, nullable=False)
    synthetic = Column(Boolean, nullable=False)
    __table_args__ = (UniqueConstraint("disposition_id", "sku"),)


class RecoveryObservationReview(Record):
    __tablename__ = "recovery_observation_reviews"
    observation_id = Column(
        ForeignKey("recovery_sale_observations.id"), nullable=False
    )
    reviewer = Column(String(128), nullable=False)
    decision = Column(String(16), nullable=False)
    ts = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (UniqueConstraint("observation_id", "reviewer"),)


class RentalMarketObservation(Record):
    __tablename__ = "rental_market_observations"
    permission_sha256 = Column(String(64), nullable=True, index=True)
    sku = Column(String(50), nullable=False)
    participant = Column(String(128), nullable=False)
    source_reference = Column(String(500), nullable=False)
    observed_on = Column(Date, nullable=False)
    price = Column(Numeric(16, 6), nullable=False)
    volume = Column(Numeric(16, 6), nullable=False)
    __table_args__ = (
        UniqueConstraint("sku", "source_reference"),
        CheckConstraint("price > 0", name="ck_rental_market_observation_price_positive"),
        CheckConstraint("volume > 0", name="ck_rental_market_observation_volume_positive"),
    )


class RentalMarketObservationReview(Record):
    __tablename__ = "rental_market_observation_reviews"
    observation_id = Column(
        ForeignKey("rental_market_observations.id"), nullable=False
    )
    reviewer = Column(String(128), nullable=False)
    decision = Column(String(16), nullable=False)
    ts = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (UniqueConstraint("observation_id", "reviewer"),)


class OraclePermissionRevocation(Record):
    """Append-only grantor-signed withdrawal claim for an exact permission."""

    __tablename__ = "oracle_permission_revocations"
    grantor = Column(String(128), nullable=False)
    permission_sha256 = Column(String(64), nullable=False, index=True)
    revocation_reference = Column(String(500), nullable=False)
    effective_on = Column(Date, nullable=False)
    reported_signed_on = Column(Date, nullable=False)
    revoked_uses = Column(JSON, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "permission_sha256", "revocation_reference",
            name="uq_oracle_permission_revocation_reference",
        ),
        CheckConstraint("length(permission_sha256) = 64", name="ck_oracle_permission_revocation_digest"),
    )


class CustodianAssertionUse(Base):
    __tablename__ = "custodian_assertion_uses"
    jti = Column(String(128), primary_key=True)
    subject = Column(String(128), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)


class WorkspaceDatabaseBinding(Base):
    __tablename__ = "workspace_database_binding"
    id = Column(Integer, primary_key=True)
    workspace_id = Column(String(128), nullable=False, unique=True)
    bound_at = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (CheckConstraint("id = 1", name="ck_workspace_binding_singleton"),)


class WorkspaceAssertionRevocation(Base):
    __tablename__ = "workspace_assertion_revocations"
    jti_sha256 = Column(String(64), primary_key=True)
    workspace_id = Column(String(128), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), nullable=False, default=utc)
    revoked_by = Column(String(128), nullable=False)
    evidence_ref = Column(String(256), nullable=False)
    approved_by = Column(String(128), nullable=True)
    approver_key_id = Column(String(16), nullable=True)
    approval_signature = Column(LargeBinary(64), nullable=True)
    approver_bundle_sha256 = Column(String(64), nullable=True)


class AccessAuditEvent(Base):
    __tablename__ = "workspace_access_audit"
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    request_id = Column(String(36), nullable=False, unique=True)
    principal = Column(String(128), nullable=True)
    role = Column(String(32), nullable=True)
    workspace_id = Column(String(128), nullable=True)
    identity_policy_sha256 = Column(String(64), nullable=True)
    identity_groups_sha256 = Column(String(64), nullable=True)
    resource_grants_sha256 = Column(String(64), nullable=True)
    assertion_jti_sha256 = Column(String(64), nullable=True)
    oidc_signing_key_id = Column(String(256), nullable=True)
    oidc_id_token_sha256 = Column(String(64), nullable=True)
    method = Column(String(16), nullable=False)
    resource = Column(String(256), nullable=False)
    decision = Column(String(16), nullable=False)
    response_status = Column(Integer, nullable=True)
    socket_close_code = Column(Integer, nullable=True)
    policy_version = Column(String(32), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (
        Index("ix_workspace_access_audit_workspace_time", "workspace_id", "occurred_at"),
        Index("ix_workspace_access_audit_principal_time", "principal", "occurred_at"),
    )


class AccessAuditAttempt(Base):
    """Durable request decision written before production API dispatch."""

    __tablename__ = "workspace_access_attempts"
    request_id = Column(String(36), primary_key=True)
    principal = Column(String(128), nullable=True)
    role = Column(String(32), nullable=True)
    workspace_id = Column(String(128), nullable=True)
    identity_policy_sha256 = Column(String(64), nullable=True)
    identity_groups_sha256 = Column(String(64), nullable=True)
    resource_grants_sha256 = Column(String(64), nullable=True)
    assertion_jti_sha256 = Column(String(64), nullable=True)
    oidc_signing_key_id = Column(String(256), nullable=True)
    oidc_id_token_sha256 = Column(String(64), nullable=True)
    method = Column(String(16), nullable=False)
    resource = Column(String(256), nullable=False)
    decision = Column(String(16), nullable=False)
    policy_version = Column(String(32), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (
        Index("ix_workspace_access_attempts_workspace_time", "workspace_id", "occurred_at"),
        Index("ix_workspace_access_attempts_principal_time", "principal", "occurred_at"),
    )


class AccessAuditResourceLink(Base):
    """Tie a dispatched request to a business record in its write transaction."""

    __tablename__ = "workspace_access_resource_links"
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    request_id = Column(
        ForeignKey("workspace_access_attempts.request_id"), nullable=False
    )
    workspace_id = Column(String(128), nullable=False)
    principal = Column(String(128), nullable=False)
    action = Column(String(64), nullable=False)
    resource_type = Column(String(64), nullable=False)
    resource_id = Column(String(256), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (
        UniqueConstraint(
            "request_id", "action", "resource_type", "resource_id",
            name="uq_workspace_access_resource_link",
        ),
        Index("ix_workspace_access_resource_links_resource", "resource_type", "resource_id"),
        Index("ix_workspace_access_resource_links_workspace_time", "workspace_id", "occurred_at"),
    )


class AccessIdempotencyReservation(Base):
    """One-use reservation preventing a client retry from redispatching a write."""

    __tablename__ = "workspace_access_idempotency"
    key_digest = Column(String(64), primary_key=True)
    request_id = Column(
        ForeignKey("workspace_access_attempts.request_id"), nullable=False, unique=True
    )
    principal = Column(String(128), nullable=False)
    workspace_id = Column(String(128), nullable=False)
    method = Column(String(16), nullable=False)
    resource = Column(String(256), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (
        Index("ix_workspace_access_idempotency_workspace_time", "workspace_id", "occurred_at"),
    )


class Vault(Linked):
    __tablename__ = "escrow_vault"
    ciphertext = Column(LargeBinary, nullable=False)
    wrapped_key = Column(LargeBinary, nullable=False)


class Approval(Record):
    __tablename__ = "escrow_approvals"
    case_id = Column(ForeignKey("recovery_cases.id"), nullable=False)
    actor = Column(String, nullable=False)
    ts = Column(DateTime(timezone=True), nullable=False, default=utc)
    __table_args__ = (UniqueConstraint("case_id", "actor"),)


class Event(Record):
    __tablename__ = "recovery_audit"
    case_id = Column(ForeignKey("recovery_cases.id"), nullable=False)
    ts = Column(DateTime(timezone=True), nullable=False, default=utc)


class Print(Record):
    __tablename__ = "compute_index_ticks"
    family = Column(String, nullable=False)
    sku = Column(String, nullable=False)
    day = Column(String, nullable=False)
    __table_args__ = (UniqueConstraint("family", "sku", "day"),)


class CollateralRemark(Linked):
    __tablename__ = "collateral_remarks"
    reference = Column(String(160), nullable=False)
    __table_args__ = (UniqueConstraint("deal_id", "reference"),)


class RviReceiptReview(Record):
    __tablename__ = "rvi_receipt_reviews"
    deal_id = Column(ForeignKey("deals.id"), nullable=False, index=True)
    remark_reference = Column(String(160), nullable=False)
    receipt_reference = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("deal_id", "remark_reference", name="uq_rvi_receipt_remark"),
        UniqueConstraint("deal_id", "receipt_reference", name="uq_rvi_receipt_reference"),
    )


class DrawGateSnapshot(Linked):
    __tablename__ = "draw_gate_snapshots"
    reference = Column(String(160), nullable=False)
    __table_args__ = (UniqueConstraint("deal_id", "reference"),)


class AbsPool(Record):
    __tablename__ = "abs_pools"
    reference = Column(String(160), nullable=False, unique=True)


class AbsPoolMembership(Base):
    """Normalized, append-only membership index for immutable ABS pool records."""

    __tablename__ = "abs_pool_memberships"
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    pool_id = Column(ForeignKey("abs_pools.id"), nullable=False)
    deal_id = Column(ForeignKey("deals.id"), nullable=False)
    __table_args__ = (
        UniqueConstraint("pool_id", "deal_id", name="uq_abs_pool_membership"),
        Index("ix_abs_pool_memberships_deal_id", "deal_id"),
    )


class AbsRemittance(Record):
    __tablename__ = "abs_remittances"
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    period_index = Column(Integer, nullable=False)
    period_ref = Column(String(64), nullable=False)
    __table_args__ = (
        UniqueConstraint("pool_id", "period_index"),
        UniqueConstraint("pool_id", "period_ref"),
    )


class AbsCashSourceAllocation(Base):
    """Globally unique, immutable allocation of a cash receipt to one remittance."""

    __tablename__ = "abs_cash_source_allocations"
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    deal_id = Column(ForeignKey("deals.id"), nullable=False)
    source_type = Column(String(32), nullable=False)
    reference = Column(String(512), nullable=False)
    pool_id = Column(ForeignKey("abs_pools.id"), nullable=False)
    remittance_id = Column(ForeignKey("abs_remittances.id"), nullable=False)
    amount_cents = Column(BigInteger, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "deal_id",
            "source_type",
            "reference",
            name="uq_abs_cash_source_allocation",
        ),
        CheckConstraint("amount_cents > 0", name="ck_abs_cash_source_allocation_amount"),
        Index("ix_abs_cash_source_allocations_pool_id", "pool_id"),
        Index("ix_abs_cash_source_allocations_remittance_id", "remittance_id"),
    )


class AbsCashCorrection(Record):
    """Immutable proposal to offset a disputed receipt against future pool cash."""

    __tablename__ = "abs_cash_corrections"
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    source_remittance_id = Column(ForeignKey("abs_remittances.id"), nullable=False)
    deal_id = Column(ForeignKey("deals.id"), nullable=False)
    source_type = Column(String(32), nullable=False)
    source_reference = Column(String(512), nullable=False)
    amount_cents = Column(BigInteger, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "pool_id", "deal_id", "source_type", "source_reference",
            name="uq_abs_cash_correction_source",
        ),
        CheckConstraint("amount_cents > 0", name="ck_abs_cash_correction_amount"),
        Index("ix_abs_cash_corrections_source_remittance_id", "source_remittance_id"),
    )


class AbsCashCorrectionReview(Record):
    """Independent immutable decision on a proposed future-cash correction."""

    __tablename__ = "abs_cash_correction_reviews"
    correction_id = Column(ForeignKey("abs_cash_corrections.id"), index=True, nullable=False)
    reviewer = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("correction_id", name="uq_abs_cash_correction_review"),
    )


class AbsCashCorrectionEvidence(Record):
    """Append-only source bytes referenced by a correction proposal."""

    __tablename__ = "abs_cash_correction_evidence"
    correction_id = Column(ForeignKey("abs_cash_corrections.id"), index=True, nullable=False)
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    evidence_sha256 = Column(String(64), nullable=False)
    evidence_classification = Column(String(32), nullable=False)
    media_type = Column(String(160), nullable=False)
    label = Column(String(160), nullable=False)
    content_bytes = Column(LargeBinary, nullable=False)
    uploaded_by = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("correction_id", name="uq_abs_cash_correction_evidence"),
        CheckConstraint("length(evidence_sha256) = 64", name="ck_abs_cash_correction_evidence_sha256"),
        CheckConstraint("length(content_bytes) > 0", name="ck_abs_cash_correction_evidence_bytes"),
    )


class AbsCashCorrectionAuthorityEvidence(Record):
    """Append-only transaction-authority document bytes cited by an officer."""

    __tablename__ = "abs_cash_correction_authority_evidence"
    correction_id = Column(ForeignKey("abs_cash_corrections.id"), index=True, nullable=False)
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    evidence_sha256 = Column(String(64), nullable=False)
    evidence_classification = Column(String(32), nullable=False)
    media_type = Column(String(160), nullable=False)
    label = Column(String(160), nullable=False)
    content_bytes = Column(LargeBinary, nullable=False)
    uploaded_by = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("correction_id", name="uq_abs_cash_correction_authority_evidence"),
        CheckConstraint("length(evidence_sha256) = 64", name="ck_abs_cash_correction_authority_evidence_sha256"),
        CheckConstraint("length(content_bytes) > 0", name="ck_abs_cash_correction_authority_evidence_bytes"),
    )


class AbsCashCorrectionApplication(Record):
    """Immutable partial or full application of an approved correction."""

    __tablename__ = "abs_cash_correction_applications"
    correction_id = Column(ForeignKey("abs_cash_corrections.id"), index=True, nullable=False)
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    remittance_id = Column(ForeignKey("abs_remittances.id"), index=True, nullable=False)
    amount_cents = Column(BigInteger, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "correction_id", "remittance_id",
            name="uq_abs_cash_correction_application_period",
        ),
        CheckConstraint("amount_cents > 0", name="ck_abs_cash_correction_application_amount"),
    )


class AbsDistributionPlan(Record):
    """Immutable, one-per-remittance plan for allocating waterfall obligations."""

    __tablename__ = "abs_distribution_plans"
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    remittance_id = Column(ForeignKey("abs_remittances.id"), index=True, nullable=False)
    revision = Column(Integer, nullable=False)
    supersedes_plan_id = Column(ForeignKey("abs_distribution_plans.id"), nullable=True)
    __table_args__ = (
        UniqueConstraint("pool_id", "remittance_id", "revision"),
        CheckConstraint("revision > 0", name="ck_abs_distribution_plan_revision"),
    )


class AbsDistributionReceiptReview(Record):
    """Independent reviewer record tying a planned payout to receipt bytes."""

    __tablename__ = "abs_distribution_receipt_reviews"
    plan_id = Column(ForeignKey("abs_distribution_plans.id"), index=True, nullable=False)
    payment_reference = Column(String(160), nullable=False)
    receipt_reference = Column(String(160), nullable=False)
    source_identity = Column(String(160), nullable=False)
    amount_cents = Column(BigInteger, nullable=False)
    evidence_sha256 = Column(String(64), nullable=False)
    __table_args__ = (
        UniqueConstraint("plan_id", "payment_reference", name="uq_abs_distribution_payment_review"),
        UniqueConstraint("source_identity", "receipt_reference", name="uq_abs_distribution_receipt_source"),
        CheckConstraint("amount_cents > 0", name="ck_abs_distribution_receipt_amount"),
    )


class AbsDistributionStatement(Record):
    """Immutable external statement rows reconciled to a frozen payout plan."""

    __tablename__ = "abs_distribution_statements"
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    remittance_id = Column(ForeignKey("abs_remittances.id"), index=True, nullable=False)
    plan_id = Column(ForeignKey("abs_distribution_plans.id"), nullable=False)
    statement_reference = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "remittance_id", "statement_reference", name="uq_abs_distribution_statement_reference"
        ),
    )


class AbsInvestorPackageSnapshot(Record):
    """Immutable package snapshot anchoring operator follow-up to an exact export."""

    __tablename__ = "abs_investor_package_snapshots"
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    package_sha256 = Column(String(64), nullable=False)
    recorded_by = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("pool_id", "package_sha256", name="uq_abs_investor_package_snapshot"),
        CheckConstraint("length(package_sha256) = 64", name="ck_abs_investor_package_snapshot_sha256"),
    )


class AbsCashExceptionFollowup(Record):
    """Append-only reviewer event linked to one sealed package exception row."""

    __tablename__ = "abs_cash_exception_followups"
    snapshot_id = Column(ForeignKey("abs_investor_package_snapshots.id"), index=True, nullable=False)
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    exception_sha256 = Column(String(64), nullable=False)
    sequence = Column(Integer, nullable=False)
    decision_reference = Column(String(200), nullable=False)
    previous_event_sha256 = Column(String(64), nullable=True)
    event_sha256 = Column(String(64), nullable=False)
    action = Column(String(40), nullable=False)
    reviewer = Column(String(160), nullable=False)
    evidence_sha256 = Column(String(64), nullable=True)
    __table_args__ = (
        UniqueConstraint("snapshot_id", "exception_sha256", "sequence", name="uq_abs_cash_exception_followup_sequence"),
        UniqueConstraint("snapshot_id", "exception_sha256", "decision_reference", name="uq_abs_cash_exception_followup_reference"),
        CheckConstraint("length(exception_sha256) = 64", name="ck_abs_cash_exception_followup_exception_sha256"),
        CheckConstraint("length(event_sha256) = 64", name="ck_abs_cash_exception_followup_event_sha256"),
        CheckConstraint("evidence_sha256 IS NULL OR length(evidence_sha256) = 64", name="ck_abs_cash_exception_followup_evidence_sha256"),
        CheckConstraint("sequence > 0", name="ck_abs_cash_exception_followup_sequence"),
    )


class AbsCashExceptionEvidence(Record):
    """Immutable evidence bytes retained against one sealed cash exception."""

    __tablename__ = "abs_cash_exception_evidence"
    snapshot_id = Column(ForeignKey("abs_investor_package_snapshots.id"), index=True, nullable=False)
    pool_id = Column(ForeignKey("abs_pools.id"), index=True, nullable=False)
    exception_sha256 = Column(String(64), nullable=False)
    evidence_sha256 = Column(String(64), nullable=False)
    evidence_classification = Column(String(32), nullable=False)
    media_type = Column(String(160), nullable=False)
    label = Column(String(160), nullable=False)
    content_bytes = Column(LargeBinary, nullable=False)
    uploaded_by = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("snapshot_id", "exception_sha256", "evidence_sha256", name="uq_abs_cash_exception_evidence"),
        CheckConstraint("length(exception_sha256) = 64", name="ck_abs_cash_exception_evidence_exception_sha256"),
        CheckConstraint("length(evidence_sha256) = 64", name="ck_abs_cash_exception_evidence_sha256"),
        CheckConstraint("length(content_bytes) > 0", name="ck_abs_cash_exception_evidence_bytes"),
    )


class AbsCashExceptionEvidenceReview(Record):
    """Immutable independent custody decision for exception evidence bytes."""

    __tablename__ = "abs_cash_exception_evidence_reviews"
    evidence_id = Column(ForeignKey("abs_cash_exception_evidence.id"), index=True, nullable=False)
    snapshot_id = Column(ForeignKey("abs_investor_package_snapshots.id"), nullable=False)
    exception_sha256 = Column(String(64), nullable=False)
    reviewer = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint("evidence_id", name="uq_abs_cash_exception_evidence_review"),
        CheckConstraint("length(exception_sha256) = 64", name="ck_abs_cash_exception_evidence_review_exception_sha256"),
    )


async def db():
    async with Session() as session:
        async with session.begin():
            yield session
