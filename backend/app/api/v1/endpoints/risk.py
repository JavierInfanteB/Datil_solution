"""Risk profiling, suitability and concentration-monitoring endpoints (RF-05, RF-06, RF-07).

Object-level access: an ADVISOR only works with their own clients and a CLIENT only reads their
own profile. Anything outside that scope answers 404 so its existence is not revealed.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import not_found
from app.core.auth import STAFF_ROLES, Principal, RoleCode, require_roles
from app.db.session import get_session
from app.models import Client
from app.schemas.risk import (
    RiskEvaluateRequest,
    RiskEvaluationResult,
    RiskProfileCreate,
    RiskProfileCreated,
    RiskProfileHistoryRead,
    RiskProfileRead,
    SuitabilityCheckRequest,
    SuitabilityCheckResult,
    SuitabilityOverrideRequest,
    SuitabilityOverrideResult,
)
from app.services import risk_monitoring_service as monitoring
from app.services import suitability_service as suitability
from app.services.risk_exposure import load_portfolio_context
from app.services.risk_monitoring_service import RiskMonitoringService
from app.services.risk_service import (
    ClientNotFoundError,
    RiskProfilingService,
    client_in_scope,
)
from app.services.suitability_service import SuitabilityEngine

router = APIRouter(tags=["risk"])

# Evaluations and overrides are an advisory / risk-control duty.
RISK_OPERATORS = (RoleCode.ADVISOR, RoleCode.RISK_COMPLIANCE, RoleCode.SYSTEM_ADMIN)
PROFILE_READERS = (*STAFF_ROLES, RoleCode.CLIENT)


async def _scoped_client(session: AsyncSession, client_id: uuid.UUID, principal: Principal) -> Client:
    client = await session.get(Client, client_id)
    if client is None or not client_in_scope(client, principal):
        raise not_found()
    return client


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


# ------------------------------------------------------------------------ risk profile


@router.post(
    "/clients/{client_id}/risk-profile",
    response_model=RiskProfileCreated,
    status_code=status.HTTP_201_CREATED,
)
async def create_risk_profile(
    client_id: uuid.UUID,
    payload: RiskProfileCreate,
    request: Request,
    principal: Principal = Depends(require_roles(*RISK_OPERATORS)),
    session: AsyncSession = Depends(get_session),
) -> RiskProfileCreated:
    """Score the questionnaire and store the result as the client's new current profile (RF-05)."""
    await _scoped_client(session, client_id, principal)
    try:
        profile, scoring = await RiskProfilingService(session).create(
            client_id,
            payload,
            actor_id=principal.user_id,
            actor_role=principal.role.value,
            request=request,
        )
    except ClientNotFoundError:
        raise not_found() from None
    return RiskProfileCreated(profile=RiskProfileRead.model_validate(profile), scoring=scoring)


@router.get("/clients/{client_id}/risk-profile", response_model=RiskProfileHistoryRead)
async def get_risk_profile(
    client_id: uuid.UUID,
    principal: Principal = Depends(require_roles(*PROFILE_READERS)),
    session: AsyncSession = Depends(get_session),
) -> RiskProfileHistoryRead:
    """Current risk profile (with its expiry status) and the append-only history."""
    await _scoped_client(session, client_id, principal)
    try:
        rows = await RiskProfilingService(session).history(client_id)
    except ClientNotFoundError:
        raise not_found() from None
    if not rows:
        raise not_found()
    items = [RiskProfileRead.model_validate(r) for r in rows]
    return RiskProfileHistoryRead(current=items[0], history=items)


# ------------------------------------------------------------------------ suitability


@router.post("/suitability/check", response_model=SuitabilityCheckResult)
async def check_suitability(
    payload: SuitabilityCheckRequest,
    principal: Principal = Depends(require_roles(*RISK_OPERATORS)),
    session: AsyncSession = Depends(get_session),
) -> SuitabilityCheckResult:
    """Pre-trade suitability check. Read-only: nothing is persisted (RF-06)."""
    await _scoped_client(session, payload.client_id, principal)
    try:
        return await SuitabilityEngine(session).check(payload)
    except (ClientNotFoundError, suitability.InstrumentNotFoundError, suitability.PortfolioNotFoundError):
        raise not_found() from None
    except suitability.PortfolioClientMismatchError:
        raise _unprocessable("The portfolio does not belong to the client") from None


@router.post(
    "/suitability/override",
    response_model=SuitabilityOverrideResult,
    status_code=status.HTTP_201_CREATED,
)
async def override_suitability(
    payload: SuitabilityOverrideRequest,
    request: Request,
    principal: Principal = Depends(require_roles(*RISK_OPERATORS)),
    session: AsyncSession = Depends(get_session),
) -> SuitabilityOverrideResult:
    """Record an advisor exception for suitability warnings (justification + client consent).

    Hard blocks cannot be overridden. Every attempt is written to the audit trail.
    """
    await _scoped_client(session, payload.client_id, principal)
    try:
        return await SuitabilityEngine(session).override(
            payload,
            actor_id=principal.user_id,
            actor_role=principal.role.value,
            request=request,
        )
    except (ClientNotFoundError, suitability.InstrumentNotFoundError, suitability.PortfolioNotFoundError):
        raise not_found() from None
    except suitability.PortfolioClientMismatchError:
        raise _unprocessable("The portfolio does not belong to the client") from None
    except suitability.HardBlockError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "A suitability hard block cannot be overridden",
                "blocks": [b.model_dump(mode="json") for b in exc.result.blocks],
            },
        ) from None
    except suitability.NothingToOverrideError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The proposal passes all suitability checks; there is nothing to override",
        ) from None


# --------------------------------------------------------------------- risk monitoring


@router.post("/risk/evaluate/{portfolio_id}", response_model=RiskEvaluationResult)
async def evaluate_portfolio_risk(
    portfolio_id: uuid.UUID,
    request: Request,
    payload: RiskEvaluateRequest | None = None,
    principal: Principal = Depends(require_roles(*RISK_OPERATORS)),
    session: AsyncSession = Depends(get_session),
) -> RiskEvaluationResult:
    """Evaluate the latest valuation snapshot against concentration, drawdown and maturity rules and
    create / refresh / auto-close the matching alerts (RF-07, RF-11)."""
    context = await load_portfolio_context(session, portfolio_id)
    if context is None or not client_in_scope(context[1], principal):
        raise not_found()
    try:
        return await RiskMonitoringService(session).evaluate(
            portfolio_id,
            payload.as_of if payload else None,
            actor_id=principal.user_id,
            actor_role=principal.role.value,
            request=request,
        )
    except monitoring.PortfolioNotFoundError:
        raise not_found() from None
    except monitoring.NoSnapshotError:
        raise _unprocessable("No valuation snapshot exists for this portfolio; run a valuation first") from None
