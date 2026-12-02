from fastapi import APIRouter

from app.api.v1 import health
from app.api.v1.endpoints import (
    accounts,
    ai,
    alerts,
    audit,
    auth,
    catalogs,
    clients,
    ingestion,
    instruments,
    performance,
    portal,
    portfolios,
    reconciliation,
    risk,
    users,
    valuation,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(audit.router)
api_router.include_router(clients.router)
api_router.include_router(accounts.router)
api_router.include_router(portfolios.router)
api_router.include_router(instruments.router)
api_router.include_router(catalogs.router)
api_router.include_router(ingestion.router)
api_router.include_router(reconciliation.router)
api_router.include_router(valuation.router)
api_router.include_router(performance.router)
api_router.include_router(risk.router)
api_router.include_router(alerts.router)
api_router.include_router(ai.router)
api_router.include_router(portal.router)
api_router.include_router(users.router)
