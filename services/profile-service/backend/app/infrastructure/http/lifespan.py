from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from loguru import logger

from app.common.configs.application import application_config
from app.common.configs.logger import setup_logger


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    setup_logger()

    logger.info(
        f"{application_config.PROJECT_NAME}:{application_config.PROJECT_VERSION} - start"
    )

    yield

    logger.info(
        f"{application_config.PROJECT_NAME}:{application_config.PROJECT_VERSION} - end"
    )
