from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError

from app.api.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import register_request_middleware
from app.db.session import AsyncSessionFactory, engine
from app.services.database_profiles import ensure_demo_profiles

logger = logging.getLogger("app.lifecycle")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logger.info(
        "service.started",
        extra={
            "event": "service.started",
            "environment": settings.app_env,
            "version": settings.app_version,
            "demoMode": settings.demo_mode,
        },
    )
    if settings.demo_mode:
        try:
            async with AsyncSessionFactory() as session:
                created = await ensure_demo_profiles(session, settings)
                await session.commit()
            if created:
                logger.info(
                    "demo_profiles.seeded",
                    extra={"event": "demo_profiles.seeded", "createdCount": created},
                )
        except SQLAlchemyError:
            logger.warning(
                "demo_profiles.seed_failed",
                extra={"event": "demo_profiles.seed_failed"},
                exc_info=True,
            )
    try:
        yield
    finally:
        await engine.dispose()
        logger.info("service.stopped", extra={"event": "service.stopped"})


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "PostgreSQL database inventory, connectivity testing, and monitoring API. "
            "Demo profiles are fictional and clearly labelled; live profiles are only "
            "contacted when Test Connection is requested."
        ),
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    register_request_middleware(app)
    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)

    return app


app = create_app()
