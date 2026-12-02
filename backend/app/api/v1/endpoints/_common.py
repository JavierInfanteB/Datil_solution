"""Helpers shared by master-data endpoints."""

import logging
from typing import Annotated

from fastapi import HTTPException, Query, status
from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def not_found(detail: str = "Not found") -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


async def paginate(session: AsyncSession, stmt: Select, limit: int, offset: int) -> tuple[list, int]:
    total = (await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    rows = (await session.execute(stmt.limit(limit).offset(offset))).scalars().all()
    return list(rows), total


async def commit(session: AsyncSession) -> None:
    """Commit, mapping constraint violations to a generic 409/422 (no DB details leaked)."""
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        logger.warning("Integrity error on commit", exc_info=exc)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The request conflicts with existing data or references an unknown record",
        ) from None
