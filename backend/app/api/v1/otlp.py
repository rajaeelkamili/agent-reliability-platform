from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, require_ingest
from app.db.session import get_db
from app.schemas.otlp import OtlpExportRequest
from app.services.ingestion import IdempotencyConflict, IngestConflict
from app.services.otlp import InvalidOtlpPayload, ingest_otlp

router = APIRouter(prefix="/otlp", tags=["otlp"])

_JSON_TYPES = {"application/json", ""}


@router.post(
    "/v1/traces",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": OtlpExportRequest.model_json_schema()}},
        }
    },
)
async def export_traces(
    request: Request,
    principal: Principal = Depends(require_ingest),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """OTLP/HTTP JSON trace export.

    The endpoint accepts the OpenTelemetry JSON encoding of `ExportTraceServiceRequest`
    and answers with an OTLP `ExportTraceServiceResponse`, so stock OpenTelemetry
    exporters can point at `{base_url}/api/v1/otlp` without a translation sidecar.
    Protobuf encoding is not accepted; send `Content-Type: application/json`.
    """
    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type not in _JSON_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="OTLP/HTTP protobuf is not supported; use the JSON encoding",
        )
    body = await request.body()
    if not body:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="request body is empty"
        )
    try:
        payload = OtlpExportRequest.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"malformed OTLP JSON: {exc.error_count()} validation error(s)",
        ) from exc

    try:
        _response, rejected, error_message, _replay = await ingest_otlp(
            db, principal.tenant_id, principal.project_id, payload
        )
    except InvalidOtlpPayload as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except (IdempotencyConflict, IngestConflict) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    partial_success: dict[str, Any] = {}
    if rejected:
        partial_success["rejectedSpans"] = rejected
        if error_message:
            partial_success["errorMessage"] = error_message
    return {"partialSuccess": partial_success}
