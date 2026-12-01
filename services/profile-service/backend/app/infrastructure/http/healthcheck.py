from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

health_router = APIRouter(tags=["health"])


@health_router.get(
    "/health",
    summary="Application health",
    description="Ручка проверки состояния программы",
    include_in_schema=False,
)
def application_health_endpoint() -> JSONResponse:
    return JSONResponse(
        content={
            "service": "application",
            "status": "health",
        },
        status_code=status.HTTP_200_OK,
    )
