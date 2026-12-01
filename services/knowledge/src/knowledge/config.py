from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/bbagent"
    app_name: str = "knowledge-service"
    app_mode: str = "api"
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_commands_topic: str = "knowledge.commands"
    kafka_events_topic: str = "knowledge.events"
    kafka_group_id: str = "knowledge-service-v1"
    embedding_model_path: str | None = None
    embedding_min_similarity: float = 0.36

    def sqlalchemy_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgres://")
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
        if not url.startswith("postgresql+psycopg://"):
            raise ValueError(
                "Knowledge service requires PostgreSQL via psycopg; SQLite is not supported"
            )
        return url


settings = Settings()
