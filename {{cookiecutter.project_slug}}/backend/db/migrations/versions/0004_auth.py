"""auth layer: users, roles, permissions (as data), sessions, set-password tokens, sign-in log.

Seeds the permission catalog and the default roles (admin, editor, viewer). Keep the lists
in sync with app/domain/permissions.py (tests/auth/test_permissions.py checks it).
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

PERMISSIONS = [
    ("items.view", "Ver ítems"),
    ("items.create", "Crear ítems"),
    ("users.view", "Ver usuarios"),
    ("users.manage", "Crear, editar, deshabilitar y desbloquear usuarios"),
    ("roles.manage", "Crear y editar roles y sus permisos"),
    ("signins.view", "Ver el registro de ingresos"),
]
ROLES = [
    ("admin", "Administración completa", [code for code, _ in PERMISSIONS]),
    ("editor", "Ver y crear ítems", ["items.view", "items.create"]),
    ("viewer", "Solo lectura", ["items.view"]),
]


def upgrade() -> None:
    now = sa.text("now()")
    op.create_table(
        "permissions",
        sa.Column("code", sa.String, primary_key=True),
        sa.Column("description", sa.String, nullable=False),
    )
    op.create_table(
        "roles",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False, unique=True),
        sa.Column("description", sa.String, nullable=False, server_default=""),
        sa.Column("is_system", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Integer, sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission_code", sa.String, sa.ForeignKey("permissions.code"), primary_key=True),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("email", sa.String, nullable=False, unique=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("run", sa.String, unique=True),
        sa.Column("auth_method", sa.String, nullable=False),
        sa.Column("password_hash", sa.String),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("failed_attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("last_sign_in_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("auth_method in ('password', 'entra', 'google', 'claveunica')", name="ck_users_auth_method"),
        sa.CheckConstraint("status in ('active', 'disabled')", name="ck_users_status"),
        sa.CheckConstraint("email = lower(email)", name="ck_users_email_lower"),
    )
    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role_id", sa.Integer, sa.ForeignKey("roles.id"), primary_key=True),
    )
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.String, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip", sa.String),
        sa.Column("user_agent", sa.String),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])
    op.create_table(
        "set_password_tokens",
        sa.Column("token_hash", sa.String, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.String, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.CheckConstraint("purpose in ('reset', 'invite')", name="ck_set_password_tokens_purpose"),
    )
    op.create_index("ix_set_password_tokens_user_id", "set_password_tokens", ["user_id"])
    op.create_table(
        "sign_in_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("email", sa.String, nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("method", sa.String, nullable=False),
        sa.Column("outcome", sa.String, nullable=False),
        sa.Column("ip", sa.String),
        sa.Column("user_agent", sa.String),
        sa.Column("detail", sa.Text),
    )
    op.create_index("ix_sign_in_events_occurred_at", "sign_in_events", ["occurred_at"])
    # Rate-limit counts (password reset requests per address / per IP in a window).
    op.create_index("ix_sign_in_events_outcome_email", "sign_in_events", ["outcome", "email", "occurred_at"])
    op.create_index("ix_sign_in_events_outcome_ip", "sign_in_events", ["outcome", "ip", "occurred_at"])

    conn = op.get_bind()
    for code, description in PERMISSIONS:
        conn.execute(
            sa.text("insert into permissions (code, description) values (:c, :d)"),
            {"c": code, "d": description},
        )
    for name, description, codes in ROLES:
        role_id = conn.execute(
            sa.text("insert into roles (name, description, is_system) values (:n, :d, true) returning id"),
            {"n": name, "d": description},
        ).scalar_one()
        for code in codes:
            conn.execute(
                sa.text("insert into role_permissions (role_id, permission_code) values (:r, :c)"),
                {"r": role_id, "c": code},
            )


def downgrade() -> None:
    for table in (
        "sign_in_events", "set_password_tokens", "sessions", "user_roles", "users",
        "role_permissions", "roles", "permissions",
    ):  # fmt: skip
        op.drop_table(table)
