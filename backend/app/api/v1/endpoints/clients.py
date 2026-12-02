import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import Limit, Offset, commit, not_found, paginate
from app.core.auth import CLIENT_DATA_WRITERS, STAFF_ROLES, require_roles
from app.db.session import get_session
from app.models import Client
from app.models.enums import ClientSegment, ClientStatus
from app.schemas.clients import ClientCreate, ClientRead, ClientUpdate
from app.schemas.common import Page

router = APIRouter(prefix="/clients", tags=["clients"])


@router.get("", response_model=Page[ClientRead], dependencies=[Depends(require_roles(*STAFF_ROLES))])
async def list_clients(
    segment: ClientSegment | None = None,
    client_status: ClientStatus | None = None,
    advisor_id: uuid.UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    session: AsyncSession = Depends(get_session),
) -> Page[ClientRead]:
    stmt = select(Client).order_by(Client.client_code)
    if segment:
        stmt = stmt.where(Client.segment == segment)
    if client_status:
        stmt = stmt.where(Client.status == client_status)
    if advisor_id:
        stmt = stmt.where(Client.advisor_id == advisor_id)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(items=[ClientRead.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/{client_id}", response_model=ClientRead, dependencies=[Depends(require_roles(*STAFF_ROLES))])
async def get_client(client_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Client:
    client = await session.get(Client, client_id)
    if client is None:
        raise not_found()
    return client


@router.post(
    "",
    response_model=ClientRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*CLIENT_DATA_WRITERS))],
)
async def create_client(payload: ClientCreate, session: AsyncSession = Depends(get_session)) -> Client:
    client = Client(**payload.model_dump())
    session.add(client)
    await commit(session)
    await session.refresh(client)
    return client


@router.patch("/{client_id}", response_model=ClientRead, dependencies=[Depends(require_roles(*CLIENT_DATA_WRITERS))])
async def update_client(
    client_id: uuid.UUID, payload: ClientUpdate, session: AsyncSession = Depends(get_session)
) -> Client:
    client = await session.get(Client, client_id)
    if client is None:
        raise not_found()
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(client, field, value)
    await commit(session)
    await session.refresh(client)
    return client


@router.delete(
    "/{client_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_roles(*CLIENT_DATA_WRITERS))],
)
async def deactivate_client(client_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Response:
    """Soft delete: financial history must be preserved, so the client is set INACTIVE."""
    client = await session.get(Client, client_id)
    if client is None:
        raise not_found()
    client.status = ClientStatus.INACTIVE
    await commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
