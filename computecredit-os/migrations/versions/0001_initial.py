from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None


def records(name, *columns, linked=False, constraints=()):
    fields = [
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
    ]
    if linked:
        fields.append(
            sa.Column(
                "deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False
            )
        )
    op.create_table(name, *fields, *columns, *constraints)
    if linked:
        op.create_index("ix_" + name + "_deal_id", name, ["deal_id"])


def valued(name, kind, **kwargs):
    return sa.Column(name, kind, nullable=False, **kwargs)


def setup_tables():
    stamp = sa.DateTime(timezone=True)
    records("deals", valued("name", sa.String(160)))
    for name in (
        "offtake_contracts",
        "colocation_licenses",
        "bom_items",
        "insurance_policies",
    ):
        records(name, linked=True)
    records("gpu_assets", valued("serial", sa.String(), unique=True), linked=True)
    records(
        "documents",
        valued("kind", sa.String()),
        valued("digest", sa.String(64)),
        linked=True,
        constraints=[sa.UniqueConstraint("deal_id", "kind", "digest")],
    )
    records(
        "cluster_telemetry",
        valued("ts", stamp),
        valued("utilization", sa.Float()),
        linked=True,
    )
    records(
        "ar_invoice_ledger",
        valued("ts", stamp),
        valued("days_to_pay", sa.Integer()),
        linked=True,
    )
    for name in ("cluster_telemetry", "ar_invoice_ledger"):
        op.create_index("ix_" + name + "_ts", name, ["ts"])
    records(
        "recovery_cases",
        valued("trigger", sa.String()),
        valued("opened", stamp),
        valued("step", sa.Integer()),
        linked=True,
    )
    records(
        "escrow_vault",
        valued("ciphertext", sa.LargeBinary()),
        valued("wrapped_key", sa.LargeBinary()),
        linked=True,
    )
    case_ref = lambda: sa.Column(
        "case_id", sa.String(36), sa.ForeignKey("recovery_cases.id"), nullable=False
    )
    records("recovery_audit", case_ref(), valued("ts", stamp))
    records(
        "escrow_approvals",
        case_ref(),
        valued("ts", stamp),
        valued("actor", sa.String()),
        constraints=[sa.UniqueConstraint("case_id", "actor")],
    )
    records(
        "compute_index_ticks",
        valued("family", sa.String()),
        valued("sku", sa.String()),
        valued("day", sa.String()),
        constraints=[sa.UniqueConstraint("family", "sku", "day")],
    )


def upgrade():
    connection = op.get_bind()
    setup_tables()
    if connection.dialect.name == "postgresql":
        op.execute("""CREATE FUNCTION reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'immutable record'; END; $$""")
    for name in ("compute_index_ticks", "recovery_audit", "escrow_approvals"):
        if connection.dialect.name == "postgresql":
            op.execute(
                f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
            )
        else:
            for action in ("UPDATE", "DELETE"):
                op.execute(
                    f"CREATE TRIGGER immutable_{name}_{action} BEFORE {action} ON {name} BEGIN SELECT RAISE(ABORT, 'immutable record'); END"
                )


def downgrade():
    connection = op.get_bind()
    for name in (
        "compute_index_ticks",
        "escrow_approvals",
        "recovery_audit",
        "escrow_vault",
        "recovery_cases",
        "ar_invoice_ledger",
        "cluster_telemetry",
        "documents",
        "gpu_assets",
        "insurance_policies",
        "bom_items",
        "colocation_licenses",
        "offtake_contracts",
        "deals",
    ):
        op.drop_table(name)
    if connection.dialect.name == "postgresql":
        op.execute("DROP FUNCTION reject_mutation()")
