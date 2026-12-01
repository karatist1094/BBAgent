# BBAgent Profile Service — backend

Backend микросервиса профилей и аутентификации **BBAgent** (**BBA**,
**Business Banking Agent**).

Сервис отвечает за identity-контур платформы бизнес-банкинга: пользователей,
realm-роли, проверку access-токенов, жизненный цикл аккаунта и
административные операции. Пользователи, пароли и роли хранятся в Keycloak.
Redis используется для rate limit и результатов Celery, RabbitMQ — как брокер
фоновых задач. Собственной реляционной БД у сервиса нет.

Банковские домены BBAgent — счета, платежи, транзакции, кредитные продукты,
финансовая аналитика и сценарии AI-агента — находятся в отдельных сервисах.
Этот backend не хранит банковские данные и не выполняет банковские операции.

Архитектура — **гексагональная (Ports & Adapters)**. Подробное описание, API,
конфигурация, тесты и production-замечания — в [../README.md](../README.md).

## Стек

- Python 3.12+;
- FastAPI;
- Keycloak 26;
- Redis;
- RabbitMQ;
- Celery + Celery Beat + Flower;
- Dishka;
- Strawberry GraphQL;
- SlowAPI;
- uv;
- Ruff + pre-commit.

## Структура

```text
backend/
├── app/
│   ├── main.py                     # app.main:app
│   ├── bootstrap/                  # сборка FastAPI, admin, mounts, routers
│   ├── common/                     # конфиги, DTO, ошибки, enums, rate limit
│   ├── container/                  # Dishka-провайдеры
│   ├── infrastructure/
│   │   ├── celery/                 # задачи и расписание
│   │   ├── http/                   # healthcheck, lifespan, middleware
│   │   ├── keycloak/               # Keycloak email-операции
│   │   ├── grpc/                   # profile identity API для mock-bank
│   │   ├── security/               # проверка access-токенов
│   │   ├── smtp/                   # SMTP и шаблоны писем
│   │   └── users/
│   │       └── adapters/
│   │           ├── input/service/  # Keycloak-адаптеры портов
│   │           └── output/api/     # REST-контроллеры и GraphQL
│   └── modules/
│       └── users/
│           ├── ports/              # порты прикладного слоя
│           └── service/
│               ├── cases/          # use case’ы
│               └── facades.py
├── logs/                           # app.log и app.json
├── tests/
│   ├── unit/                       # use cases с fake-портами
│   ├── integration/                # FastAPI + Dishka + fake Keycloak
│   ├── factories/                  # тестовые данные
│   └── fakes/                      # fake Keycloak
├── .env                            # единственный реальный env backend
├── .env.example
├── Dockerfile
├── pyproject.toml
├── pytest.ini
├── README.md
└── uv.lock
```

## Как устроен слой users

```text
REST / GraphQL
      │
      ▼
use cases (modules/users/service/cases)
      │
      ▼
ports (modules/users/ports)
      ▲
      │
adapters (infrastructure/users/adapters/input/service)
      │
      ▼
Keycloak Admin / OpenID
```

- Use case’ы не импортируют Keycloak и FastAPI.
- Keycloak-адаптеры реализуют порты.
- Dishka связывает порты с адаптерами и use case’ы с портами.
- REST-контроллеры и GraphQL — входящие адаптеры.
- Тарифные роли `free`, `standard`, `ultima` и роль `admin` — общий контракт
  авторизации сервисов BBAgent.

## Запуск

Из корня `profile-service`:

```bash
docker compose up -d --build
docker compose ps
curl -fsS http://localhost:8001/health
```

> Compose использует `env_file: .env`, поэтому корневой `.env` обязателен.
> Создайте его копией `backend/.env`: `cp backend/.env .env`.

Из `backend/` для локальной разработки:

```bash
uv sync
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Для локального запуска с хоста измените в `.env`:

```dotenv
KC_URL=http://localhost:8080
KC_COMPUTER_URL=http://localhost:8080
REDIS_HOST=localhost
RABBITMQ_HOST=localhost
```

## Celery

Worker:

```bash
uv run celery -A app.infrastructure.celery.utils:celery_worker worker \
  --loglevel=info --concurrency=2
```

Beat:

```bash
uv run celery -A app.infrastructure.celery.utils:celery_worker beat \
  --loglevel=info
```

Flower:

```bash
uv run celery -A app.infrastructure.celery.utils:celery_worker flower \
  --port=5555
```

## Тесты

```bash
uv sync --group dev
uv run pytest -m unit
uv run pytest -m integration
uv run pytest
```

С покрытием:

```bash
uv run pytest --cov=app --cov-report=term-missing
```

Структура:

```text
tests/
├── unit/          # use cases с fake-портами
├── integration/   # FastAPI + Dishka + fake Keycloak
├── factories/     # тестовые данные
└── fakes/         # fake Keycloak
```

## Проверки

```bash
uv run python -m compileall app
uv run pytest
uv run ruff check app tests
uv run pre-commit run --all-files
```

Smoke-сценарий и диагностика описаны в [../README.md](../README.md).

## Важно

- `celery_worker` и `celery_beat` в Compose используют образ, а не bind-mount.
  После изменений в коде задач их нужно пересоздать:

  ```bash
  docker compose up -d --build --force-recreate celery_worker celery_beat backend
  ```

- Для `/api/v1/users/me` нужен access-токен со scope `openid`.
- Action-письма Keycloak в текущей конфигурации используют `KC_ADMIN_ID`;
  для production лучше отдельный клиент приложения.
- Проверка TLS для Keycloak-клиентов отключена (`verify=False`). Для
  production её нужно включить.
- CORS не настроен: прямые запросы из браузера требуют gateway или
  дополнительного middleware.
