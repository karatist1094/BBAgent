# Контракты интеграции · v1

| Транспорт | Файл для клиента и обработчика |
|---|---|
| Kafka | [Схемы семи топиков](kafka.schema.json). Выберите `#/$defs/<имя топика>` и проверяйте целиком значение записи. Ключ записи равен `run_id`. Для CreateDraft реквизиты передаются в `payload.arguments`. |
| HTTP между сервисами | [OpenAPI](internal.openapi.json). Базовый URL выбирается по сервису в tags. Описаны решение Agent, профиль пользователя и реализованный маршрут подписи Bank MX Demo. |
| RabbitMQ | [Позиционные аргументы задачи process_step](process-step.schema.json). Издатель вызывает Celery с очередью `ai.steps`, аргументами `["step-1"]` и пустыми kwargs. Служебный конверт формирует Celery. |

Банк MX Demo также формирует уведомления PaymentStatus о смене состояния. У них есть `state_version`, а `causation_id` указывает на предыдущее событие или исходную трассу. Координатор связывает их с сохранённым платежом по `payment_id` и применяет только новую версию. Ответ на явную Kafka-команду сохраняет её `command_id`.

Топики и правила доставки заданы в [командном ТЗ](../../../TEAM_SPEC.md). Ниже приведён проект формата сообщений для реализации адаптеров. HTTP-контракты Agent и Profile уже имеют реализацию. Примеры банковских данных и результатов поиска синтетические.

## Coordinator · доставка и корреляция

Каждая запись Kafka имеет ключ `run_id` и [JSON-конверт](envelope.schema.json). Например, первое сообщение из `ui.commands` выглядит так:

```json
{
  "event_id": "evt-1",
  "type": "ChatSubmitted",
  "schema_version": 1,
  "run_id": "run-1",
  "trace_id": "trace-1",
  "causation_id": null,
  "timestamp": "2026-12-01T10:00:00Z",
  "payload": {"command_id": "chat-1", "owner_id": "user-1", "message": "Какой у меня баланс?"}
}
```

При повторной доставке сохраняются `event_id` и ключ партиции. Каждый ответ на команду банка или знаний содержит исходный `command_id` в payload и в `causation_id`, как в фикстурах. Для прочих производных событий `causation_id` указывает на вызвавшее событие. Обработчик атомарно сохраняет обработанный ID, состояние и outbox, затем подтверждает offset. Ошибку схемы и исчерпанные попытки отправляет на диагностику с исходным ID.

## Web · браузер и Kafka

| Топик | Тип | Обязательные поля payload | Когда обрабатывать |
|---|---|---|---|
| ui.commands | ChatSubmitted | command_id, owner_id, message | Создать запуск или продолжить его после уточнения. BFF получает owner_id из сессии |
| ui.commands | PaymentApproved | command_id, decision_id, payment_id, draft_version | Привязать решение человека к подписанной версии документа |
| ui.commands | EditDraft | command_id, payment_id, draft_version, changes | Проверить владельца и версию, после изменения показать обновлённую карточку |
| ui.commands | CancelDraft | command_id, payment_id, draft_version | Отменить открытый черновик соответствующей версии |
| ui.events | RunUpdated | version, state | Применить снимок с более высокой целой версией. По состоянию передаются message, card, rejection или bank_result |

Например, payload завершённого S1: `{"version":2,"state":"COMPLETED","message":"Доступно 800,00 BYN"}`. Карточка ожидающего подписи платежа содержит payment_id, draft_version, получателя, счёт, назначение, сумму, валюту, комиссию и итог.

| Браузер → BFF | Результат |
|---|---|
| POST /chat с текстом и ключом повтора | 202 с run_id. Повтор возвращает тот же запуск |
| GET /runs/{id} | Снимок запуска владельца с version |
| GET /runs/{id}/events | SSE с обновлениями. После обрыва клиент получает снимок и продолжает с его версии |
| POST /payments/{id}/confirm | BFF проверяет сессию, CSRF, одноразовый токен, версию и передаёт OTP напрямую в банковский /sign |

OTP, токен карточки и банковские ключи остаются в доверенном HTTP-канале. PaymentApproved обновляет трассу. Финансовый статус приходит от банка. [Спецификация Web](../../web/README.md)

## Agent · RabbitMQ, HTTP и Kafka

Координатор сохраняет контекст и публикует Celery-задачу `process_step(step_id)` в долговечную очередь `ai.steps`. Worker загружает контекст и вызывает `POST /steps` с JSON и заголовком `X-Service-Token`.

| Сообщение | Поля |
|---|---|
| Запрос JSON | schema_version=1, run_id, step_id, trace_id, message, history, observations, allowed_actions |
| Ответ 200 | step_id исходного шага, action из allowed_actions, arguments по схеме действия, evidence из ID переданных observations |
| agent.events · AgentDecision | payload равен телу проверенного ответа 200 |
| agent.events · AgentFailed | payload содержит step_id, code и retryable из ошибки. При сетевом сбое worker назначает транспортный код |

Worker фиксирует первое решение по step_id вместе с outbox. Для 503/504 и обрыва связи выполняет ограниченные повторы. Для 400/401/403 завершает шаг. Для 502 Agent возвращает retryable=true, политику повторов worker нужно согласовать. Оркестратор принимает решение только для текущего шага и останавливает цикл после восьми шагов. [Поля, ограничения и ошибки](../../agent/CONTRACT.md) · [Проверяемые примеры HTTP](../../agent/docs/contract-examples)

## Bank · команды и результаты

В `bank.commands` поле type задаёт операцию. Payload содержит стабильный command_id, owner_id из контекста запуска и аргументы операции. Для действий агента формат аргументов задан в §4.2 [контракта Agent](../../agent/CONTRACT.md).

| Вход координатора | Команда банку | Аргументы |
|---|---|---|
| list_accounts / get_balance | Balance | filters из bank_read, пустой объект для списка счетов |
| get_transactions / find_counterparty | Transactions / FindCounterparty | filters с интервалом или query для поиска. Для чтения выбранного документа передайте его document_id как payment_id. |
| calculate_forecast | Forecast | filters с currency и target_date или horizon_days |
| draft | CreateDraft | arguments действия draft |
| EditDraft / CancelDraft | EditDraft / CancelDraft | payment_id, draft_version, для изменения также changes |
| get_payment_status или потеря ответа | PaymentStatus | payment_id исходного платежа |

В списке счетов `preferred_for_debit: true` отмечает явное предпочтение тестового профиля. При нескольких счетах одной валюты используйте это предпочтение только при его однозначности. Реквизиты счёта остаются видимыми до подтверждения.

Пример payload команды Balance: `{"command_id":"balance-1","owner_id":"user-1","filters":{}}`. Ответ `bank.events / BankResult` содержит command_id, operation, status и данные операции. Суммы передаются десятичными строками с валютой. При отказе банк передаёт rejection_reasons, при неполных данных — причину или missing_fields. Для платежа возвращает payment_id, draft_version и фактический статус. [Примеры BankResult и их преобразования в observations](../../agent/src/test/resources/fixtures/observations)

Адаптер читает клиента, его контрагентов, баланс счёта и документы через GET. Создание и изменение документа используют POST и PATCH. Подпись вызывает доверенный обработчик BFF через POST /api/v1/clients/{id}/documents/{documentId}/sign. После таймаута координатор запрашивает PaymentStatus. Статус «Принят банком» отображается до следующего банковского результата. [Маршруты, заголовки и порядок подписи](../../../TEAM_SPEC.md) · [Спецификация банка](../../bank/README.md)

## Knowledge · поиск правил

В `knowledge.commands / SearchRules` payload содержит command_id и query. При объяснении отказа также передаются rule_id и rule_version из банковского результата. Пример: `{"command_id":"rules-1","query":"Почему отклонён платёж?","rule_id":"POL-003","rule_version":"v1"}`.

В `knowledge.events / RulesFound` payload содержит command_id, status, rules и empty_reason. При FOUND возвращается от одного до трёх фрагментов с rule_id, version, excerpt и source. При EMPTY возвращаются пустой массив и причина. Координатор передаёт фрагменты агенту как observation с собственным ID для evidence. [Успешный ответ](../../agent/src/test/resources/fixtures/observations/10-s7-rules-found-pol003.json) · [Пустая выдача](../../agent/src/test/resources/fixtures/observations/11-knowledge-rules-found-empty.json)

## Profile Service · идентификация пользователя

Web получает профиль вызовом `GET /api/v1/users/me` с `Authorization: Bearer <access_token>` и scope `openid profile`. Ответ 200 содержит Keycloak sub, preferred_username и доступные атрибуты профиля. В этом проекте контракта owner_id соответствует sub. Полномочие подписывать конкретный платёж проверяет банк. Для профиля в командном ТЗ не предусмотрен топик Kafka.

Регистрация выполняется через POST /api/v1/users/create (201), обновление профиля через PUT /api/v1/users/me (204), закрытие через PUT /api/v1/users/close/me (204). Полные тела запросов и ответов, правила доступа, лимиты и административный API описаны в [контракте Profile Service](../../profile-service/README.md#api).

## Переходы запуска

| Событие или решение | Следующее состояние и действие |
|---|---|
| Первое ChatSubmitted | RUNNING, поставить первый шаг |
| Решение bank_read или search_rules | RUNNING, сохранить ожидаемый command_id и отправить команду |
| Ожидаемый BankResult или RulesFound | RUNNING, приложить observation и поставить следующий шаг |
| clarify | WAITING_CLARIFICATION, показать вопрос. Ответ владельца возобновляет RUNNING |
| Банк создал черновик | WAITING_CONFIRMATION, показать карточку с версией |
| PaymentApproved | Сохранить решение. Сопоставить с BankResult по платежу и версии независимо от порядка доставки |
| Банк подтвердил результат подписи | Обновить карточку фактическим статусом и опубликовать RunUpdated |
| answer / подтверждённая отмена / окончательный AgentFailed | COMPLETED / CANCELLED / FAILED соответственно, опубликовать RunUpdated |

Дубликат или ответ на устаревшие шаг, команду либо версию не запускает действие повторно.
