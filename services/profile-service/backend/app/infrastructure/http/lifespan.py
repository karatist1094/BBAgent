from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from loguru import logger

from app.common.configs.application import application_config
from app.common.configs.keycloak import keycloak_config
from app.common.configs.logger import setup_logger
from app.infrastructure.grpc.profile_identity import start_profile_grpc_server
from app.infrastructure.keycloak.bootstrap import bootstrap_keycloak


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    setup_logger()
    grpc_server = None
    if not application_config.is_test:
        if keycloak_config.KC_BOOTSTRAP_ON_STARTUP and keycloak_config.KC_ADMIN_PASSWORD:
            try:
                await bootstrap_keycloak()
            except Exception as exc:
                logger.warning(
                    "Startup Keycloak bootstrap failed ({}); continuing startup",
                    type(exc).__name__,
                )
        grpc_server = await start_profile_grpc_server()

    logger.info(
        f"{application_config.PROJECT_NAME}:{application_config.PROJECT_VERSION} - start"
    )

    try:
        yield
    finally:
        if grpc_server is not None:
            await grpc_server.stop(grace=5)

    logger.info(
        f"{application_config.PROJECT_NAME}:{application_config.PROJECT_VERSION} - end"
    )
