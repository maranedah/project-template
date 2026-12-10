"""Permission catalog and seeded roles.

Permissions are `resource.action` codes. The backend asks for them through
`require_permission(P.ITEMS_VIEW)`; a role is just a set of codes stored in the database,
so roles are editable at runtime. Migration 0004 seeds this catalog and DEFAULT_ROLES
(tests/auth/test_permissions.py keeps them in sync).

Add a permission: a constant here, a row in a new migration, and the roles that get it.
"""

from __future__ import annotations

from dataclasses import dataclass


class P:
    ITEMS_VIEW = "items.view"
    ITEMS_CREATE = "items.create"
    USERS_VIEW = "users.view"
    USERS_MANAGE = "users.manage"
    ROLES_MANAGE = "roles.manage"
    SIGNINS_VIEW = "signins.view"


@dataclass(frozen=True)
class PermissionDef:
    code: str
    description: str


PERMISSIONS: tuple[PermissionDef, ...] = (
    PermissionDef(P.ITEMS_VIEW, "Ver ítems"),
    PermissionDef(P.ITEMS_CREATE, "Crear ítems"),
    PermissionDef(P.USERS_VIEW, "Ver usuarios"),
    PermissionDef(P.USERS_MANAGE, "Crear, editar, deshabilitar y desbloquear usuarios"),
    PermissionDef(P.ROLES_MANAGE, "Crear y editar roles y sus permisos"),
    PermissionDef(P.SIGNINS_VIEW, "Ver el registro de ingresos"),
)


@dataclass(frozen=True)
class RoleDef:
    name: str
    description: str
    permissions: tuple[str, ...]


ADMIN_ROLE = "admin"

DEFAULT_ROLES: tuple[RoleDef, ...] = (
    RoleDef(ADMIN_ROLE, "Administración completa", tuple(p.code for p in PERMISSIONS)),
    RoleDef("editor", "Ver y crear ítems", (P.ITEMS_VIEW, P.ITEMS_CREATE)),
    RoleDef("viewer", "Solo lectura", (P.ITEMS_VIEW,)),
)
