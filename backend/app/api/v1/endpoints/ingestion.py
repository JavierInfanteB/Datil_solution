"""Batch ingestion endpoints (RF-02). Restricted to OPERATIONS and SYSTEM_ADMIN."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile

from app.api.v1.endpoints._common import Limit, Offset, not_found, paginate
from app.core.auth import OPERATIONS_ROLES, Principal, require_roles
from app.db.session import get_session
from app.models import IngestionBatch
from app.models.enums import IngestionBatchType, IngestionFormat, IngestionStatus
from app.schemas.common import Page
from app.schemas.ingestion import IngestionBatchDetail, IngestionBatchRead
from app.services.ingestion_service import DuplicateBatchError, IngestionService

router = APIRouter(prefix="/ingestion", tags=["ingestion"])

# Largest accepted upload (bytes); MAX_BATCH_ROWS bounds the row count independently.
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

_UPLOAD_DOC = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "properties": {"file": {"type": "string", "format": "binary"}},
                    "required": ["file"],
                }
            },
            "application/json": {
                "schema": {
                    "oneOf": [
                        {"type": "array", "items": {"type": "object"}},
                        {
                            "type": "object",
                            "properties": {"rows": {"type": "array", "items": {"type": "object"}}},
                        },
                    ]
                }
            },
            "text/csv": {"schema": {"type": "string"}},
        },
    }
}


def _too_large() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        detail=f"Payload exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB",
    )


def _unsupported(detail: str = "Unsupported payload; send a CSV or JSON file") -> HTTPException:
    return HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=detail)


def _declared_length(request: Request) -> int | None:
    value = request.headers.get("content-length")
    return int(value) if value is not None and value.isdigit() else None


def _format_from_upload(filename: str | None, content_type: str | None) -> IngestionFormat:
    name = (filename or "").lower()
    kind = (content_type or "").split(";")[0].strip().lower()
    if name.endswith(".csv") or kind in {"text/csv", "application/csv"}:
        return IngestionFormat.CSV
    if name.endswith(".json") or kind == "application/json":
        return IngestionFormat.JSON
    raise _unsupported("File must be .csv or .json")


async def read_payload(request: Request) -> tuple[bytes, IngestionFormat]:
    """Return the raw payload and its format from a multipart upload or a JSON/CSV body."""
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    declared = _declared_length(request)
    if declared is not None and declared > MAX_UPLOAD_BYTES + 64 * 1024:  # + multipart framing
        raise _too_large()

    if content_type == "multipart/form-data":
        if declared is None:
            raise HTTPException(status_code=status.HTTP_411_LENGTH_REQUIRED, detail="Content-Length required")
        form = await request.form(max_files=1, max_fields=1)
        try:
            upload = form.get("file")
            if not isinstance(upload, UploadFile):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Multipart field 'file' is required"
                )
            raw = await upload.read(MAX_UPLOAD_BYTES + 1)
            source_format = _format_from_upload(upload.filename, upload.content_type)
        finally:
            await form.close()
    elif content_type in {"application/json", "text/csv", "application/csv"}:
        chunks: list[bytes] = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise _too_large()
            chunks.append(chunk)
        raw = b"".join(chunks)
        source_format = IngestionFormat.JSON if content_type == "application/json" else IngestionFormat.CSV
    else:
        raise _unsupported()

    if len(raw) > MAX_UPLOAD_BYTES:
        raise _too_large()
    if not raw.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Payload is empty")
    return raw, source_format


async def _ingest(
    batch_type: IngestionBatchType,
    request: Request,
    response: Response,
    principal: Principal,
    session: AsyncSession,
) -> IngestionBatch:
    raw, source_format = await read_payload(request)
    try:
        batch = await IngestionService(session).ingest(
            batch_type,
            raw,
            source_format,
            actor_id=principal.user_id,
            actor_role=principal.role.value,
            request=request,
        )
    except DuplicateBatchError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "This payload was already processed", "batch_id": str(exc.batch_id)},
        ) from None
    # A rejected batch is stored (FAILED, nothing applied) and reported with its row errors.
    response.status_code = (
        status.HTTP_201_CREATED if batch.status is IngestionStatus.PROCESSED else status.HTTP_422_UNPROCESSABLE_ENTITY
    )
    return batch


@router.post(
    "/transactions",
    response_model=IngestionBatchDetail,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=_UPLOAD_DOC,
    summary="Ingest transactions (CSV/JSON); settled trades update positions atomically",
)
async def ingest_transactions(
    request: Request,
    response: Response,
    principal: Principal = Depends(require_roles(*OPERATIONS_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> IngestionBatch:
    return await _ingest(IngestionBatchType.TRANSACTIONS, request, response, principal, session)


@router.post(
    "/market-prices",
    response_model=IngestionBatchDetail,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=_UPLOAD_DOC,
    summary="Ingest daily closing prices (CSV/JSON)",
)
async def ingest_market_prices(
    request: Request,
    response: Response,
    principal: Principal = Depends(require_roles(*OPERATIONS_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> IngestionBatch:
    return await _ingest(IngestionBatchType.MARKET_PRICES, request, response, principal, session)


@router.post(
    "/exchange-rates",
    response_model=IngestionBatchDetail,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=_UPLOAD_DOC,
    summary="Ingest FX rates (CSV/JSON)",
)
async def ingest_exchange_rates(
    request: Request,
    response: Response,
    principal: Principal = Depends(require_roles(*OPERATIONS_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> IngestionBatch:
    return await _ingest(IngestionBatchType.EXCHANGE_RATES, request, response, principal, session)


@router.get("/batches", response_model=Page[IngestionBatchRead], dependencies=[Depends(require_roles(*OPERATIONS_ROLES))])
async def list_batches(
    batch_type: IngestionBatchType | None = None,
    batch_status: Annotated[IngestionStatus | None, Query(alias="status")] = None,
    limit: Limit = 50,
    offset: Offset = 0,
    session: AsyncSession = Depends(get_session),
) -> Page[IngestionBatchRead]:
    stmt = select(IngestionBatch).order_by(IngestionBatch.created_at.desc(), IngestionBatch.id)
    if batch_type:
        stmt = stmt.where(IngestionBatch.batch_type == batch_type)
    if batch_status:
        stmt = stmt.where(IngestionBatch.status == batch_status)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(items=[IngestionBatchRead.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get(
    "/batches/{batch_id}",
    response_model=IngestionBatchDetail,
    dependencies=[Depends(require_roles(*OPERATIONS_ROLES))],
)
async def get_batch(batch_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> IngestionBatch:
    batch = await session.get(IngestionBatch, batch_id)
    if batch is None:
        raise not_found()
    return batch
