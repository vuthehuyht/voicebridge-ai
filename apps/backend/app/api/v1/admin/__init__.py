"""System Admin Portal REST API Router Package (`/api/v1/admin/*`)."""

from fastapi import APIRouter, Depends

from app.api.deps import require_admin
from app.api.v1.admin.anti_abuse import router as anti_abuse_router
from app.api.v1.admin.hosts import router as hosts_router
from app.api.v1.admin.operations import router as operations_router
from app.api.v1.admin.payments import router as payments_router
from app.api.v1.admin.pricing import router as pricing_router
from app.api.v1.admin.promos import router as promos_router
from app.api.v1.admin.stats import router as stats_router

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)

router.include_router(stats_router)
router.include_router(hosts_router)
router.include_router(anti_abuse_router)
router.include_router(pricing_router)
router.include_router(payments_router)
router.include_router(promos_router)
router.include_router(operations_router)
