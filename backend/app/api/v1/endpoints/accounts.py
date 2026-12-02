import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import Limit, Offset, commit, not_found, paginate
from app.core.auth import CLIENT_DATA_WRITERS, STAFF_ROLES, require_roles
from app.db.session import get_session
from app.models import Account
from app.models.enums import AccountStatus
from app.schemas.accounts import AccountCreate, AccountRead, AccountUpdate
from app.schemas.common import Page

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=Page[AccountRead], dependencies=[Depends(require_roles(*STAFF_ROLES))])
async def list_accounts(
    client_id: uuid.UUID | None = None,
    account_status: AccountStatus | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    session: AsyncSession = Depends(get_session),
) -> Page[AccountRead]:
    stmt = select(Account).order_by(Account.account_number)
    if client_id:
        stmt = stmt.where(Account.client_id == client_id)
    if account_status:
        stmt = stmt.where(Account.status == account_status)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(items=[AccountRead.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/{account_id}", response_model=AccountRead, dependencies=[Depends(require_roles(*STAFF_ROLES))])
async def get_account(account_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Account:
    account = await session.get(Account, account_id)
    if account is None:
        raise not_found()
    return account


@router.post(
    "",
    response_model=AccountRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*CLIENT_DATA_WRITERS))],
)
async def create_account(payload: AccountCreate, session: AsyncSession = Depends(get_session)) -> Account:
    account = Account(**payload.model_dump())
    session.add(account)
    await commit(session)
    await session.refresh(account)
    return account


@router.patch("/{account_id}", response_model=AccountRead, dependencies=[Depends(require_roles(*CLIENT_DATA_WRITERS))])
async def update_account(
    account_id: uuid.UUID, payload: AccountUpdate, session: AsyncSession = Depends(get_session)
) -> Account:
    account = await session.get(Account, account_id)
    if account is None:
        raise not_found()
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(account, field, value)
    await commit(session)
    await session.refresh(account)
    return account


@router.delete(
    "/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_roles(*CLIENT_DATA_WRITERS))],
)
async def close_account(account_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Response:
    """Soft delete: the account is marked CLOSED."""
    account = await session.get(Account, account_id)
    if account is None:
        raise not_found()
    account.status = AccountStatus.CLOSED
    await commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
