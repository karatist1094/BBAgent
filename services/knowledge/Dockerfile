FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini ./
COPY alembic ./alembic
COPY src ./src
COPY data ./data
CMD ["sh", "-c", "alembic upgrade head && uvicorn knowledge.app:app --host 0.0.0.0 --port 8080"]
