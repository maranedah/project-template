"""HTTP routes for items. Schemas are inlined here — they are the HTTP contract,
mirrored 1:1 by frontend/src/api/types.ts (change both in the same task)."""

from __future__ import annotations

from datetime import datetime

{% if cookiecutter.auth == "password" -%}
from fastapi import APIRouter, Depends
{% else -%}
from fastapi import APIRouter
{% endif -%}
from pydantic import BaseModel

{% if cookiecutter.auth == "password" -%}
from app.application.auth import actor_of
{% endif -%}
from app.application.item_service import ItemService
{% if cookiecutter.auth == "password" -%}
from app.domain.identity import Principal
from app.domain.permissions import P
from app.infrastructure.auth.deps import require_permission
{% endif %}

class ItemIn(BaseModel):
    name: str
    source: str


class ItemOut(BaseModel):
    id: int
    name: str
    source: str
    created_at: datetime


def build_router(service: ItemService) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get(
        "/items",
        response_model=list[ItemOut],
{%- if cookiecutter.auth == "password" %}
        dependencies=[Depends(require_permission(P.ITEMS_VIEW))],
{%- endif %}
    )
    def list_items() -> list[ItemOut]:
        return [ItemOut(id=i.id, name=i.name, source=i.source, created_at=i.created_at) for i in service.list_items()]  # type: ignore[arg-type]

    @router.post(
        "/items",
        response_model=ItemOut,
        status_code=201,
{%- if cookiecutter.auth == "password" %}
    )
    def create_item(
        payload: ItemIn, principal: Principal = Depends(require_permission(P.ITEMS_CREATE))
    ) -> ItemOut:
        item = service.create_item(payload.name, payload.source, actor_of(principal.user))
{%- else %}
    )
    def create_item(payload: ItemIn) -> ItemOut:
        item = service.create_item(payload.name, payload.source)
{%- endif %}
        return ItemOut(id=item.id, name=item.name, source=item.source, created_at=item.created_at)  # type: ignore[arg-type]

    return router
