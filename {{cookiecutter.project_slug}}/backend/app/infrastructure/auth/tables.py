"""SQLAlchemy Core tables of the auth layer (created by migration 0004)."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

metadata = MetaData()

permissions = Table(
    "permissions", metadata,
    Column("code", String, primary_key=True),
    Column("description", String, nullable=False),
)  # fmt: skip

roles = Table(
    "roles", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String, nullable=False, unique=True),
    Column("description", String, nullable=False, server_default=""),
    Column("is_system", Boolean, nullable=False, server_default="false"),
)  # fmt: skip

role_permissions = Table(
    "role_permissions", metadata,
    Column("role_id", Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_code", String, ForeignKey("permissions.code"), primary_key=True),
)  # fmt: skip

users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True),
    Column("email", String, nullable=False, unique=True),
    Column("name", String, nullable=False),
    Column("run", String, unique=True),
    Column("auth_method", String, nullable=False),
    Column("password_hash", String),
    Column("status", String, nullable=False),
    Column("failed_attempts", Integer, nullable=False, server_default="0"),
    Column("locked_until", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_sign_in_at", DateTime(timezone=True)),
)  # fmt: skip

user_roles = Table(
    "user_roles", metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", Integer, ForeignKey("roles.id"), primary_key=True),
)  # fmt: skip

sessions = Table(
    "sessions", metadata,
    Column("token_hash", String, primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("ip", String),
    Column("user_agent", String),
)  # fmt: skip

set_password_tokens = Table(
    "set_password_tokens", metadata,
    Column("token_hash", String, primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("purpose", String, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)  # fmt: skip

sign_in_events = Table(
    "sign_in_events", metadata,
    Column("id", Integer, primary_key=True),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("email", String, nullable=False),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="SET NULL")),
    Column("method", String, nullable=False),
    Column("outcome", String, nullable=False),
    Column("ip", String),
    Column("user_agent", String),
    Column("detail", Text),
)  # fmt: skip
