"""Normalize immutable ABS pool membership for relationship queries."""

from uuid import NAMESPACE_URL, uuid5

from alembic import op
import sqlalchemy as sa


revision = "0035"
down_revision = "0034"


def upgrade():
    op.create_table(
        "abs_pool_memberships",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False
        ),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.UniqueConstraint("pool_id", "deal_id", name="uq_abs_pool_membership"),
    )
    op.create_index(
        "ix_abs_pool_memberships_deal_id",
        "abs_pool_memberships",
        ["deal_id"],
    )

    bind = op.get_bind()
    pools = sa.table(
        "abs_pools",
        sa.column("id", sa.String(36)),
        sa.column("data", sa.JSON()),
    )
    memberships = sa.table(
        "abs_pool_memberships",
        sa.column("id", sa.String(36)),
        sa.column("pool_id", sa.String(36)),
        sa.column("deal_id", sa.String(36)),
    )
    for pool_id, data in bind.execute(sa.select(pools.c.id, pools.c.data)):
        if not isinstance(data, dict):
            raise RuntimeError(f"ABS pool {pool_id} has no membership document")
        members = data.get("members")
        if members is None:
            members = [
                {"deal_id": deal_id} for deal_id in data.get("deal_ids", [])
            ]
        if not isinstance(members, list):
            raise RuntimeError(f"ABS pool {pool_id} has an invalid membership list")
        deal_ids = set()
        for member in members:
            deal_id = member.get("deal_id") if isinstance(member, dict) else None
            if not isinstance(deal_id, str) or not deal_id:
                raise RuntimeError(f"ABS pool {pool_id} has an invalid member")
            deal_ids.add(deal_id)
        for deal_id in sorted(deal_ids):
            bind.execute(
                memberships.insert().values(
                    id=str(uuid5(NAMESPACE_URL, f"abs-pool-membership/{pool_id}/{deal_id}")),
                    pool_id=pool_id,
                    deal_id=deal_id,
                )
            )

    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON abs_pool_memberships "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_abs_pool_memberships_{action} "
                f"BEFORE {action} ON abs_pool_memberships "
                "BEGIN SELECT RAISE(ABORT,'immutable abs_pool_memberships'); END"
            )


def downgrade():
    op.drop_table("abs_pool_memberships")
