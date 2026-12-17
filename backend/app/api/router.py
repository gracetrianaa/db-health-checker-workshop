from fastapi import APIRouter

from app.api.routes import databases, health, health_checks, overview

api_router = APIRouter()
api_router.include_router(health.router, tags=["system"])
api_router.include_router(overview.router, tags=["overview"])
api_router.include_router(databases.router, prefix="/databases", tags=["databases"])
api_router.include_router(health_checks.router, prefix="/databases", tags=["health-checks"])
