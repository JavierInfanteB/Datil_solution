"""Master catalogs (RF-12): currencies, sectors, asset classes. Writes are System Admin only."""

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import commit, not_found
from app.core.auth import ADMIN_ONLY, ALL_ROLES, require_roles
from app.db.session import get_session
from app.models import AssetClassCatalog, Currency, Sector
from app.schemas.catalogs import (
    AssetClassRead,
    AssetClassUpdate,
    CurrencyCreate,
    CurrencyRead,
    CurrencyUpdate,
    SectorCreate,
    SectorRead,
    SectorUpdate,
)

router = APIRouter(prefix="/catalogs", tags=["catalogs"])

READ = [Depends(require_roles(*ALL_ROLES))]
WRITE = [Depends(require_roles(*ADMIN_ONLY))]


# ---------------------------------------------------------------- currencies
@router.get("/currencies", response_model=list[CurrencyRead], dependencies=READ)
async def list_currencies(session: AsyncSession = Depends(get_session)) -> list[Currency]:
    return list((await session.execute(select(Currency).order_by(Currency.code))).scalars())


@router.get("/currencies/{code}", response_model=CurrencyRead, dependencies=READ)
async def get_currency(code: str, session: AsyncSession = Depends(get_session)) -> Currency:
    currency = await session.get(Currency, code.upper())
    if currency is None:
        raise not_found()
    return currency


@router.post("/currencies", response_model=CurrencyRead, status_code=status.HTTP_201_CREATED, dependencies=WRITE)
async def create_currency(payload: CurrencyCreate, session: AsyncSession = Depends(get_session)) -> Currency:
    currency = Currency(**payload.model_dump())
    session.add(currency)
    await commit(session)
    await session.refresh(currency)
    return currency


@router.patch("/currencies/{code}", response_model=CurrencyRead, dependencies=WRITE)
async def update_currency(
    code: str, payload: CurrencyUpdate, session: AsyncSession = Depends(get_session)
) -> Currency:
    currency = await session.get(Currency, code.upper())
    if currency is None:
        raise not_found()
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(currency, field, value)
    await commit(session)
    await session.refresh(currency)
    return currency


# ---------------------------------------------------------------- sectors
@router.get("/sectors", response_model=list[SectorRead], dependencies=READ)
async def list_sectors(session: AsyncSession = Depends(get_session)) -> list[Sector]:
    return list((await session.execute(select(Sector).order_by(Sector.code))).scalars())


@router.get("/sectors/{code}", response_model=SectorRead, dependencies=READ)
async def get_sector(code: str, session: AsyncSession = Depends(get_session)) -> Sector:
    sector = await session.get(Sector, code.upper())
    if sector is None:
        raise not_found()
    return sector


@router.post("/sectors", response_model=SectorRead, status_code=status.HTTP_201_CREATED, dependencies=WRITE)
async def create_sector(payload: SectorCreate, session: AsyncSession = Depends(get_session)) -> Sector:
    sector = Sector(**payload.model_dump())
    session.add(sector)
    await commit(session)
    await session.refresh(sector)
    return sector


@router.patch("/sectors/{code}", response_model=SectorRead, dependencies=WRITE)
async def update_sector(
    code: str, payload: SectorUpdate, session: AsyncSession = Depends(get_session)
) -> Sector:
    sector = await session.get(Sector, code.upper())
    if sector is None:
        raise not_found()
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(sector, field, value)
    await commit(session)
    await session.refresh(sector)
    return sector


# ---------------------------------------------------------------- asset classes
# Codes are tied to the `asset_class` database enum, so only descriptive fields can change.
@router.get("/asset-classes", response_model=list[AssetClassRead], dependencies=READ)
async def list_asset_classes(session: AsyncSession = Depends(get_session)) -> list[AssetClassCatalog]:
    return list((await session.execute(select(AssetClassCatalog).order_by(AssetClassCatalog.code))).scalars())


@router.get("/asset-classes/{code}", response_model=AssetClassRead, dependencies=READ)
async def get_asset_class(code: str, session: AsyncSession = Depends(get_session)) -> AssetClassCatalog:
    asset_class = await session.get(AssetClassCatalog, code.upper())
    if asset_class is None:
        raise not_found()
    return asset_class


@router.patch("/asset-classes/{code}", response_model=AssetClassRead, dependencies=WRITE)
async def update_asset_class(
    code: str, payload: AssetClassUpdate, session: AsyncSession = Depends(get_session)
) -> AssetClassCatalog:
    asset_class = await session.get(AssetClassCatalog, code.upper())
    if asset_class is None:
        raise not_found()
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(asset_class, field, value)
    await commit(session)
    await session.refresh(asset_class)
    return asset_class
