import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import Limit, Offset, commit, not_found, paginate
from app.core.auth import ALL_ROLES, INSTRUMENT_WRITERS, require_roles
from app.db.session import get_session
from app.models import Instrument
from app.models.enums import AssetClass
from app.schemas.common import Page
from app.schemas.instruments import InstrumentCreate, InstrumentRead, InstrumentUpdate

router = APIRouter(prefix="/instruments", tags=["instruments"])


@router.get("", response_model=Page[InstrumentRead], dependencies=[Depends(require_roles(*ALL_ROLES))])
async def list_instruments(
    asset_class: AssetClass | None = None,
    currency: str | None = None,
    is_active: bool | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    session: AsyncSession = Depends(get_session),
) -> Page[InstrumentRead]:
    stmt = select(Instrument).order_by(Instrument.ticker)
    if asset_class:
        stmt = stmt.where(Instrument.asset_class == asset_class)
    if currency:
        stmt = stmt.where(Instrument.currency == currency.upper())
    if is_active is not None:
        stmt = stmt.where(Instrument.is_active == is_active)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(items=[InstrumentRead.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/{instrument_id}", response_model=InstrumentRead, dependencies=[Depends(require_roles(*ALL_ROLES))])
async def get_instrument(instrument_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Instrument:
    instrument = await session.get(Instrument, instrument_id)
    if instrument is None:
        raise not_found()
    return instrument


@router.post(
    "",
    response_model=InstrumentRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*INSTRUMENT_WRITERS))],
)
async def create_instrument(payload: InstrumentCreate, session: AsyncSession = Depends(get_session)) -> Instrument:
    instrument = Instrument(**payload.model_dump())
    session.add(instrument)
    await commit(session)
    await session.refresh(instrument)
    return instrument


@router.patch("/{instrument_id}", response_model=InstrumentRead, dependencies=[Depends(require_roles(*INSTRUMENT_WRITERS))])
async def update_instrument(
    instrument_id: uuid.UUID, payload: InstrumentUpdate, session: AsyncSession = Depends(get_session)
) -> Instrument:
    instrument = await session.get(Instrument, instrument_id)
    if instrument is None:
        raise not_found()
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(instrument, field, value)
    await commit(session)
    await session.refresh(instrument)
    return instrument


@router.delete(
    "/{instrument_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_roles(*INSTRUMENT_WRITERS))],
)
async def deactivate_instrument(instrument_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Response:
    """Soft delete: positions and transactions keep referencing the instrument."""
    instrument = await session.get(Instrument, instrument_id)
    if instrument is None:
        raise not_found()
    instrument.is_active = False
    await commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
