"""AI-powered insights: portfolio commentary and plain-language alert explanations (Sub-Task 7).

Both endpoints are POST because they trigger an external LLM call (cost, latency) even though they do
not change any stored data. Object-level access mirrors the rest of the API: a CLIENT only reaches
their own portfolios/alerts and an ADVISOR only those of their own clients; anything outside that
scope answers 404 so its existence is not revealed. When no LLM is configured, or the provider fails,
the service answers with deterministic templates (`source == "FALLBACK"`).
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import not_found
from app.core.auth import ALL_ROLES, PORTFOLIO_READERS, Principal, require_roles
from app.db.session import get_session
from app.models import Alert
from app.schemas.ai import (
    AIChatRequest,
    AIChatResponse,
    AlertExplanation,
    AlertExplanationRequest,
    PortfolioCommentary,
    PortfolioCommentaryRequest,
)
from app.services.ai_service import AIService
from app.services.risk_exposure import load_portfolio_context
from app.services.risk_service import client_in_scope
from app.services.valuation_service import SnapshotNotFoundError

router = APIRouter(prefix="/ai", tags=["ai"])

COMMENTARY_READERS = PORTFOLIO_READERS
ALERT_EXPLAINERS = ALL_ROLES


@router.post("/portfolio-commentary", response_model=PortfolioCommentary)
async def portfolio_commentary(
    payload: PortfolioCommentaryRequest,
    principal: Principal = Depends(require_roles(*COMMENTARY_READERS)),
    session: AsyncSession = Depends(get_session),
) -> PortfolioCommentary:
    """Narrative review of a portfolio: summary, performance drivers and risk / concentration brief."""
    context = await load_portfolio_context(session, payload.portfolio_id)
    if context is None or not client_in_scope(context[1], principal):
        raise not_found()
    portfolio, _ = context
    try:
        return await AIService(session).portfolio_commentary(
            portfolio,
            as_of=payload.as_of,
            period=payload.period,
            audience=payload.audience,
            language=payload.language,
        )
    except SnapshotNotFoundError:
        raise not_found("No valuation snapshot found for the specified portfolio and date") from None


@router.post("/explain-alert", response_model=AlertExplanation)
async def explain_alert(
    payload: AlertExplanationRequest,
    principal: Principal = Depends(require_roles(*ALERT_EXPLAINERS)),
    session: AsyncSession = Depends(get_session),
) -> AlertExplanation:
    """Plain-language rationale for a compliance / suitability / risk alert."""
    alert = await session.get(Alert, payload.alert_id)
    if alert is None:
        raise not_found()
    context = await load_portfolio_context(session, alert.portfolio_id)
    if context is None or not client_in_scope(context[1], principal):
        raise not_found()
    return await AIService(session).explain_alert(alert, audience=payload.audience, language=payload.language)


@router.post("/chat", response_model=AIChatResponse)
async def ai_chat(
    payload: AIChatRequest,
    principal: Principal = Depends(require_roles(*ALL_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> AIChatResponse:
    """Interactive financial assistant responding to queries on concepts, balances, and advisor contact (Requirement 6)."""
    if payload.portfolio_id:
        context = await load_portfolio_context(session, payload.portfolio_id)
        if context is None or not client_in_scope(context[1], principal):
            raise not_found()
    return await AIService(session).chat(
        message=payload.message,
        portfolio_id=payload.portfolio_id,
        language=payload.language,
    )
