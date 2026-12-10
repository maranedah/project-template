"""List contract: `?page=1&page_size=25&sort=field&dir=asc|desc` -> `Page` ->
`{"items": [...], "total": n, "page": 1, "page_size": 25}`."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from app.domain.models import ValidationError

PAGE_SIZE_DEFAULT = 25
PAGE_SIZE_MAX = 200
# Exports: hard cap (no unbounded queries).
EXPORT_MAX_ROWS = 50_000

Direction = Literal["asc", "desc"]


@dataclass(frozen=True, slots=True)
class PageParams:
    page: int = 1
    page_size: int = PAGE_SIZE_DEFAULT
    sort: str | None = None
    dir: Direction = "asc"

    def __post_init__(self) -> None:
        if self.page < 1:
            raise ValidationError("La página debe ser mayor o igual a 1")
        if not 1 <= self.page_size <= EXPORT_MAX_ROWS:
            raise ValidationError(f"El tamaño de página debe estar entre 1 y {PAGE_SIZE_MAX}")
        if self.dir not in ("asc", "desc"):
            raise ValidationError("La dirección debe ser asc o desc")

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @classmethod
    def for_export(cls, sort: str | None = None, dir: Direction = "asc") -> PageParams:
        """Whole list in one page, capped at `EXPORT_MAX_ROWS`."""
        return cls(page=1, page_size=EXPORT_MAX_ROWS, sort=sort, dir=dir)


@dataclass(slots=True)
class Page[T]:
    items: list[T]
    total: int
    page: int
    page_size: int

    def map[U](self, fn: Callable[[T], U]) -> Page[U]:
        return Page(
            items=[fn(i) for i in self.items],
            total=self.total,
            page=self.page,
            page_size=self.page_size,
        )

    @classmethod
    def from_list(cls, items: Sequence[T], params: PageParams) -> Page[T]:
        """Paginate an in-memory sequence (in-memory twins and tests)."""
        data = list(items)
        return cls(
            items=data[params.offset : params.offset + params.page_size],
            total=len(data),
            page=params.page,
            page_size=params.page_size,
        )
