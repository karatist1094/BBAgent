from pydantic import BaseModel, ConfigDict


class BaseDTO(BaseModel):
    """Базовый DTO с необходимыми настройками"""

    model_config = ConfigDict(
        from_attributes=True,
    )
