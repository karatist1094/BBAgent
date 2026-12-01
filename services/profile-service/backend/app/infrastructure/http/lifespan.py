from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from loguru import logger

from app.common.configs.application import application_config
from app.common.configs.logger import setup_logger
from app.infrastructure.grpc.profile_identity import start_profile_grpc_server


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    setup_logger()
    grpc_server = None
    if not application_config.is_test:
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
