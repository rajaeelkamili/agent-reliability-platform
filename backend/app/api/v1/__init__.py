from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.benchmarks import router as benchmarks_router
from app.api.v1.costs import router as costs_router
from app.api.v1.evaluations import router as evals_router
from app.api.v1.experiments import router as experiments_router
from app.api.v1.failures import router as failures_router
from app.api.v1.governance import router as governance_router
from app.api.v1.health import router as health_router
from app.api.v1.ingest import router as ingest_router
from app.api.v1.models import router as models_router
from app.api.v1.otlp import router as otlp_router
from app.api.v1.routing import router as routing_router
from app.api.v1.traces import router as traces_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(ingest_router)
api_router.include_router(otlp_router)
api_router.include_router(traces_router)
api_router.include_router(models_router)
api_router.include_router(benchmarks_router)
api_router.include_router(evals_router)
api_router.include_router(routing_router)
api_router.include_router(costs_router)
api_router.include_router(experiments_router)
api_router.include_router(failures_router)
api_router.include_router(analytics_router)
api_router.include_router(governance_router)
api_router.include_router(admin_router)
api_router.include_router(audit_router)
