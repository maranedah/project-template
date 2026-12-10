"""mail_outbox: stored outgoing mail with attempts and status (MailService.flush sends it)."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mail_outbox",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("to_addrs", sa.Text, nullable=False),
        sa.Column("subject", sa.Text, nullable=False),
        sa.Column("payload", sa.Text, nullable=False),
        sa.Column("status", sa.String, nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text, nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        # sensitive: the body holds a one-time link; it is replaced by a placeholder once sent.
        sa.Column("sensitive", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_mail_outbox_status_id", "mail_outbox", ["status", "id"])


def downgrade() -> None:
    op.drop_index("ix_mail_outbox_status_id", table_name="mail_outbox")
    op.drop_table("mail_outbox")
