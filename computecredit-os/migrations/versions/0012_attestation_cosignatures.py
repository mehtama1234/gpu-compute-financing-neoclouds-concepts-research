"""Create the co-signature store before readers access facility metadata."""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade():
    # Earlier releases created this table on the first signature read or write.
    op.execute("""
CREATE TABLE IF NOT EXISTS attestation_cosignatures (
    target_type VARCHAR(64) NOT NULL,
    target_id VARCHAR(64) NOT NULL,
    digest VARCHAR(64) NOT NULL,
    signer_role VARCHAR(64) NOT NULL,
    seq INTEGER NOT NULL,
    attestation_json TEXT NOT NULL,
    PRIMARY KEY (target_type, target_id, digest, signer_role)
)
""")


def downgrade():
    # 0011 uses the same table. Preserve signatures on rollback.
    pass
