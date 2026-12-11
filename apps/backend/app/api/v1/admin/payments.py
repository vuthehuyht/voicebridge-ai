"""System Admin Payments, Manual VietQR Reconcile & Refunds Router (ADM-04 / FR-607)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.client_ip import extract_client_ip
from app.api.deps import get_admin_payment_service, require_admin
from app.models.user import User
from app.schemas.requests.admin_payments import (
    AdminReconcileTransactionRequest,
    AdminRefundTransactionRequest,
)
from app.schemas.responses.admin_payments import (
    AdminTransactionActionResponse,
    AdminTransactionListResponse,
)
from app.services.admin_payment_service import AdminPaymentService

router = APIRouter(tags=["admin"])


@router.get("/transactions", response_model=AdminTransactionListResponse)
async def list_admin_transactions(
    service: Annotated[AdminPaymentService, Depends(get_admin_payment_service)],
    provider: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    tx_type: Annotated[str | None, Query(alias="type")] = None,
    q: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[datetime | None, Query(alias="dateTo")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> AdminTransactionListResponse:
    """List platform-wide payment transactions with filters and VAT metadata."""
    return await service.list_transactions(
        provider=provider,
        status=status,
        tx_type=tx_type,
        q=q,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )


@router.get("/transactions/export")
async def export_admin_transactions_csv(
    service: Annotated[AdminPaymentService, Depends(get_admin_payment_service)],
    provider: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    tx_type: Annotated[str | None, Query(alias="type")] = None,
    q: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[datetime | None, Query(alias="dateTo")] = None,
) -> Response:
    """Export filtered payment transactions + VAT invoicing info as UTF-8 BOM CSV."""
    csv_body = await service.export_transactions_csv(
        provider=provider,
        status=status,
        tx_type=tx_type,
        q=q,
        date_from=date_from,
        date_to=date_to,
    )
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="voicebridge-transactions-vat.csv"'
        },
    )


@router.post("/transactions/{tx_id}/reconcile", response_model=AdminTransactionActionResponse)
async def reconcile_admin_transaction(
    tx_id: str,
    payload: AdminReconcileTransactionRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminPaymentService, Depends(get_admin_payment_service)],
) -> AdminTransactionActionResponse:
    """Manually reconcile a PENDING/EXPIRED VietQR payment with a bank statement code."""
    return await service.reconcile_vietqr_transaction(
        admin=admin,
        tx_id=tx_id,
        payload=payload,
        ip_address=extract_client_ip(request),
    )


@router.post("/transactions/{tx_id}/refund", response_model=AdminTransactionActionResponse)
async def refund_admin_transaction(
    tx_id: str,
    payload: AdminRefundTransactionRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminPaymentService, Depends(get_admin_payment_service)],
) -> AdminTransactionActionResponse:
    """Refund a SUCCEEDED Stripe/VietQR transaction and optionally claw back credits."""
    return await service.refund_transaction(
        admin=admin,
        tx_id=tx_id,
        payload=payload,
        ip_address=extract_client_ip(request),
    )
