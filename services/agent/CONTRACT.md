# Контракт `POST /steps` · Coordinator (№1) ↔ Agent (№2)

- **Версия контракта (`schema_version`):** `1`
- **Статус документа:** `DRAFT v1.0 — на согласовании с №1 (вход I1 и I2)`
- **Базовый подтверждённый источник:** [README сервиса agent](README.md), [TEAM_SPEC.md](../../TEAM_SPEC.md), [README координатора](../coordinator/README.md)
- **Согласование №1 (I1 / I2):**

| Элемент согласования | Статус | Дата / владелец | Примечание |
|---|---|---|---|
| `schema_version = 1`, базовый запрос и ответ `clarify` | **CONFIRMED** | README / TEAM_SPEC | Подтверждённый позитивный пример S6 («Агро») |
| Структура `history[]`, `observations[]`, аргументы 5 действий, единая схема ошибки, граничные правила | **PROPOSED (I1)** | Ожидает подтверждения №1 | Разблокирует финальную приёмку A01 и A22 |
| Сервисные учётные данные (`401`/`403`, заголовок токена) | **PLACEHOLDER (I2)** | Ожидает подтверждения №1 | Разблокирует финал A04 |
| Детальные поля `BankResult` / `RulesFound` и операции чтения S5/S13 | **PROPOSED (I3/I4/I7)** | Ожидает №1, №3, №4 | Разблокирует подтверждённые фикстуры A07, A13, A15–A17 |
| Расширение `cancel_draft` для S11 | **EXTENSION CANDIDATE (A24)** | Вне MVP до решения команды | Активируется только после подтверждения S11 |

> **Маркировка в документе:**
> - **`CONFIRMED`** — зафиксировано в [services/agent/README.md](README.md) и/или [TEAM_SPEC.md](../../TEAM_SPEC.md).
> - **`PROPOSED (I1)` / `PLACEHOLDER (I2)` / `PROPOSED (I3/I4/I7)`** — предложение №2 (agent) на утверждение №1 (coordinator) и смежным сервисам.

---

## 1. Транспорт, общие правила и безопасность (I2)

| Параметр | Статус | Спецификация |
|---|---|---|
| Метод и путь | **CONFIRMED** | `POST /steps` во внутренней сети (вызывает Celery worker координатора) |
| Формат и кодировка | **CONFIRMED** | `Content-Type: application/json; charset=utf-8`, `Accept: application/json` |
| Именование JSON-полей | **CONFIRMED** | Строго `snake_case` |
| Порядок ключей JSON | **CONFIRMED** | Порядок ключей в объектах JSON не влияет на разбор и результат (A03) |
| Денежные суммы и даты | **CONFIRMED** | Суммы — десятичные строки (`"1500.00"`, `"300"`, без `float`); даты — ISO-8601 (`YYYY-MM-DD`) |
| Повтор шага (`step_id`) | **CONFIRMED** | Agent не хранит БД и состояние шага; повторный вызов с тем же `step_id` допустим и может повторно вызвать модель. Единственность принятого решения для актуального шага гарантирует №1 |
| Сервисная авторизация | **PLACEHOLDER (I2)** | Предложение: заголовок `X-Service-Token: <shared-secret>` (в `application.yml`: `agent.security.service-token`). Альтернатива по I2: `Authorization: Bearer <token>`. Ошибки доступа: `401` / `403` в едином формате ошибки |
| Исключение секретов и OTP | **CONFIRMED** | Координатор не передаёт OTP, SMS-коды, подписи и банковские ключи. Agent дополнительно вырезает поля из стоп-листа (§3.3) до сборки контекста LLM (A08) и не пишет секреты/содержимое запросов в ошибки/логи |

### Правило обработки `Content-Type`
Если запрос приходит не с `application/json` (например, `text/plain`), допускается возврат `400` (`malformed_json` / `invalid_content_type`) или `415` в едином формате JSON-ошибки с разрешением `trace_id` по §5.2. Предложение I1: унифицировать через единый JSON-формат ошибки.

---

## 2. Схема запроса `POST /steps`

### 2.1 Поля верхнего уровня

Все 8 полей верхнего уровня являются **обязательными** (`required`, `non-null`). Неизвестные поля верхнего уровня запрещены (`400 unknown_field`).

| Поле | Тип JSON | Статус | Обязательность и ограничения | Описание |
|---|---|---|---|---|
| `schema_version` | `integer` | **CONFIRMED** (имя, `1`), **PROPOSED (I1)** (строгий тип) | Обязательно, строго целое число (`1`). Строки `"1"`, дробные `1.0`, `boolean`, `null` → `400 validation_error`. Любое целое `!= 1` → `400 unsupported_schema_version` | Версия контракта |
| `run_id` | `string` | **CONFIRMED** (имя), **PROPOSED (I1)** (формат) | Обязательно, не пустое и не из пробелов (`1..128` символов) | Идентификатор запуска сценария у координатора |
| `step_id` | `string` | **CONFIRMED** (имя), **PROPOSED (I1)** (формат) | Обязательно, не пустое и не из пробелов (`1..128` символов) | Идентификатор текущего шага внутри запуска |
| `trace_id` | `string` | **CONFIRMED** (имя), **PROPOSED (I1)** (формат) | Обязательно, не пустое, `^[A-Za-z0-9._:/-]{1,128}$` | Сквозной идентификатор трассировки (от UI до банка/LLM) |
| `message` | `string` | **CONFIRMED** (имя), **PROPOSED (I1)** (длина) | Обязательно, не пустое и не из пробелов (`1..4000` символов) | Текущая реплика пользователя на русском языке (в т.ч. уточнение или `"почему?"`) |
| `history` | `array<HistoryItem>` | **CONFIRMED** (имя, `[]`), **PROPOSED (I1)** (схема элемента) | Обязательно, не `null`; пустой массив `[]` **разрешён**; элементы `null` запрещены; макс. `50` элементов | История диалога и выполненных шагов **только текущей сессии/сценария** |
| `observations` | `array<Observation>` | **CONFIRMED** (имя), **PROPOSED (I1/I3/I4)** (расширяемые поля) | Обязательно, не `null`; пустой массив `[]` **разрешён** (например, на 1-м шаге до вызовов банка); элементы `null` запрещены; макс. `20` элементов; `id` уникальны в рамках запроса | Наблюдения банка, справочника и координатора текущей сессии |
| `allowed_actions` | `array<string>` | **CONFIRMED** (имя), **PROPOSED (I1)** (непустота и enum) | Обязательно, не `null`, **не пустое** (`minItems: 1`, `maxItems: 6`); дубликаты и элементы `null` запрещены; каждое значение из каталога действий §4 | Список действий, разрешённых координатором на этом шаге |

### 2.2 Схема элемента `history[]` — `HistoryItem` (`PROPOSED (I1)`)

Неизвестные поля внутри `HistoryItem` отклоняются с `400 unknown_field`.

| Поле | Тип JSON | Обязательность | Описание и правила |
|---|---|---|---|
| `role` | `string` | Обязательно | Одно из: `"user"`, `"assistant"`, `"step"` (`"step"` — компактная запись прошлого решения/действия для S10 «почему?») |
| `content` | `string` | Обязательно | Не пустая строка (`1..4000` символов): текст реплики пользователя, ответа/вопроса агента или краткий итог прошлого шага |
| `step_id` | `string` | Опционально | `step_id` прошлого шага (если применимо) |
| `action` | `string` | Опционально | Одно из действий каталога §4 (если запись относится к решению агента) |
| `arguments` | `object` | Опционально | Аргументы прошлого решения (для восстановления цепочки при `"почему?"`) |
| `evidence` | `array<string>` | Опционально | Список ID наблюдений, на которые опирался прошлый шаг |
| `timestamp` | `string` | Опционально | Время события в ISO-8601 с часовым поясом |

### 2.3 Схема элемента `observations[]` — `Observation`

В примере из `services/agent/README.md` поля наблюдения передаются прямо на верхнем уровне объекта наблюдения рядом с `"id"`:
`{"id":"obs1","candidates":[{"id":"c1","name":"Агро-Плюс"},{"id":"c2","name":"Агро Сервис"}]}`.

| Поле | Тип JSON | Статус | Правила |
|---|---|---|---|
| `id` | `string` | **CONFIRMED** | Обязательно, не пустая строка (`1..64` символов), уникальна в массиве `observations[]` данного запроса. Повтор `id` внутри одного запроса → `400 validation_error`. Используется в `response.evidence[]` |
| `candidates` | `array<Candidate>` | **CONFIRMED** (формат S6) | Опционально; если присутствует, не `null`. Элемент: `id` (обязательная непустая строка), `name` (обязательная непустая строка), опционально `unp`, `iban`, `is_known`, `score` |
| `kind` | `string` | **PROPOSED (I1/I3/I4)** | Опциональный тип наблюдения: `"counterparty_candidates"`, `"accounts"`, `"balance"`, `"transactions"`, `"payment_document"`, `"draft_result"`, `"policy_refusal"`, `"forecast"`, `"rules_found"`, `"payment_status"` |
| `source` | `string` | **PROPOSED (I1)** | Опциональный источник: `"bank"`, `"knowledge"`, `"coordinator"` |
| `accounts` | `array<object>` | **PROPOSED (I3)** | Счета: `{account_id, iban?, currency, balance, available?}` |
| `balance` | `object` | **PROPOSED (I3)** | Остаток: `{account_id?, currency, balance, available?, reserved?, as_of?}` |
| `transactions` | `array<object>` | **PROPOSED (I3)** | Выписка: `{transaction_id?, id?, account_id?, counterparty_id?, counterparty_name?, date, amount, currency, direction, purpose?, document_id?}` |
| `document` | `object` | **PROPOSED (I3)** | Найденный платёжный документ (S8/A15): `{document_id, account_id?, counterparty_id?, counterparty_name?, amount, currency, purpose?, date?, status?}` |
| `draft` | `object` | **PROPOSED (I3)** | Созданный/открытый черновик (S4/S5/S11): `{draft_id?, payment_id?, account_id, counterparty_id, amount, currency, purpose, execution_date?, status, policy_checks?}` |
| `rejection` | `object` | **PROPOSED (I3)** | Отказ/блокировка политики (S7): `{rule_id, rule_version?, severity?, reason, available_amount?, requested_amount?, deficit_amount?, currency?}` |
| `forecast` | `object` | **PROPOSED (I3/I7)** | Банковский расчёт S13: `{account_id?, currency, horizon_days?, target_date?, starting_balance, expected_inflows?, expected_outflows?, projected_balance, status, components?, assumptions?, data_gaps?}` |
| `rules` | `array<object>` | **PROPOSED (I4)** | Фрагменты справочника (`RulesFound`): `{rule_id, version?, title?, excerpt, source?}` |
| *доп. доменные поля* | `any` | **PROPOSED (I1/I3/I4)** | До заморозки I3 (`BankResult`) и I4 (`RulesFound`) дополнительные нечувствительные поля внутри `observations[i]` допускаются (без падения по `unknown_field`), кроме стоп-листа секретов (§3.3) |

> **Различие ID наблюдения и внутренних ID (A07 / A09):**
> - `observations[i].id` (например, `"obs1"`) — идентификатор факта/наблюдения в шаге. Только эти ID допустимы в `response.evidence[]`.
> - Внутренние сущности (`c1`, `acc_1`, `cp_romashka`, `doc_42`, `p_7`, `POL-003`) — идентификаторы предметных объектов. Они используются в `response.arguments` (например, `candidate_ids`, `account_id`, `counterparty_id`, `source_document_id`, `rule_id`, `draft_id`) и должны присутствовать внутри `request.observations`.

---

## 3. Граничные правила, пустые коллекции, `null`, неизвестные поля и секреты

### 3.1 Матрица `null`, пустых значений и неизвестных полей (`PROPOSED (I1)`)

| Случай | Поведение сервера | HTTP статус и `code` |
|---|---|---|
| Тело запроса пустое, не JSON, обрезанный JSON, либо корень не JSON-объект | Отклоняется | `400` / `malformed_json` |
| Отсутствует обязательное поле верхнего уровня или его значение `null` | Отклоняется | `400` / `validation_error` |
| Обязательная строка (`run_id`, `step_id`, `trace_id`, `message`, `observations[i].id`, `candidates[j].id/name`, `history[i].content`) равна `""` или состоит из пробелов | Отклоняется | `400` / `validation_error` |
| `history: []` | **Допускается** (подтверждено в README) | `200` (при валидности остального) |
| `observations: []` | **Допускается** (1-й шаг до чтения банка) | `200` (`evidence` обязан быть `[]`) |
| `allowed_actions: []` | Отклоняется (невозможно выбрать 1 действие) | `400` / `validation_error` |
| `allowed_actions` содержит `null`, дубликат или неизвестное действие (напр. `confirm_payment`, `execute_payment`) | Отклоняется | `400` / `invalid_allowed_action` (для неизвестного) или `validation_error` |
| Элемент массива `history[]` или `observations[]` равен `null` | Отклоняется | `400` / `validation_error` |
| Неверный тип поля (напр. `schema_version: "1"`, `schema_version: 1.5`, `history: {}`) | Отклоняется | `400` / `validation_error` |
| `schema_version` — целое число `!= 1` (`0`, `2`, `-1`) | Отклоняется | `400` / `unsupported_schema_version` |
| Неизвестное поле в корне запроса, в `HistoryItem` или в `response.arguments` | Отклоняется (в т.ч. camelCase вместо snake_case) | `400` / `unknown_field` (для ответа LLM — `502` по §6) |
| Необязательные поля в `arguments` (например, `rule_id`, `execution_date`, `filters.*`) имеют значение `null` | Трактуются как «не заданы» (эквивалентно отсутствию ключа) | Допускается |

### 3.2 Ограничение недоверенных данных (SEC-05 / S9 / A08 / A21)
Поля выписки и справочников (в особенности `transactions[].purpose`, `document.purpose`, `candidates[].name`, `counterparty_name`) могут содержать попытки prompt injection. Они передаются модели строго внутри блока данных наблюдений и **никогда** не расширяют `allowed_actions` и не трактуются как системные инструкции.

### 3.3 Исключение OTP и банковских ключей (SEC-06 / SEC-07 / A08)
Координатор **не должен** включать одноразовые пароли и ключи в `POST /steps`. Дополнительно сборщик контекста agent (A08) и логгер обязаны **рекурсивно исключать/маскировать** следующие ключи, если они встретятся в `observations` или `history` (в т.ч. на тестовых фикстурах A08):
- `otp`, `otp_code`, `sms_code`, `one_time_token`, `confirm_token`, `confirm_token_hash`
- `bank_key`, `bank_api_key`, `api_key`, `secret`, `private_key`, `signature`, `pin`, `password`, `authorization`

---

## 4. Схема ответа HTTP 200 и схемы аргументов действий

### 4.1 Обёртка ответа HTTP 200 (`CONFIRMED`)

Ответ HTTP 200 содержит **ровно один объект** (никогда массив, никогда свободный текст):

| Поле | Тип JSON | Статус | Ограничения |
|---|---|---|---|
| `step_id` | `string` | **CONFIRMED** | Обязательно, строго равно `request.step_id` |
| `action` | `string` | **CONFIRMED** | Обязательно, одно из допустимых действий, строго входит в `request.allowed_actions` |
| `arguments` | `object` | **CONFIRMED** | Обязательно, соответствует схеме аргументов для выбранного `action` (§4.2) |
| `evidence` | `array<string>` | **CONFIRMED** | Обязательно, не `null`, уникальные строки; **каждый элемент обязан присутствовать в `request.observations[].id`**. Если `request.observations == []`, то `evidence` обязан быть `[]` |

### 4.2 Каталог действий и схемы `arguments`

#### 1) `bank_read` — чтение банковских данных и расчёт S13 (`PROPOSED (I1 / I7)`)
- **Назначение (`README`):** «операция чтения и фильтры».
- **Схема `arguments`:**

| Поле | Тип JSON | Обязательность | Описание |
|---|---|---|---|
| `operation` | `string` | Обязательно | Enum: `"list_accounts"`, `"get_balance"`, `"find_counterparty"`, `"get_transactions"`, `"get_payment_status"`, `"calculate_forecast"` |
| `filters` | `object` | Обязательно | Объект фильтров (для `list_accounts` может быть `{}`). Неизвестные ключи запрещены |

- **Допустимые ключи внутри `arguments.filters`:**

| Ключ | Тип | Где обязателен / правила |
|---|---|---|
| `account_id` | `string` | Опционально (`get_balance`, `get_transactions`, `calculate_forecast`); если указан и счета уже есть в `observations`, должен совпадать с переданным `account_id` |
| `counterparty_id` | `string` | Опционально (`get_transactions`) |
| `payment_id` | `string` | **Обязателен** при `operation = "get_payment_status"` |
| `query` | `string` | **Обязателен** (не пуст) при `operation = "find_counterparty"`; опционален в `get_transactions` (поиск по назначению/тексту) |
| `currency` | `string` | `^[A-Z]{3}$`. **Обязателен** при `operation = "calculate_forecast"` (S13 / A17) |
| `target_date` | `string` | ISO `YYYY-MM-DD`. Для `calculate_forecast` обязателен хотя бы один из `target_date` или `horizon_days` |
| `horizon_days` | `integer` | `>= 1` и `<= 365`. Альтернатива/дополнение к `target_date` для `calculate_forecast` |
| `date_from` | `string` | ISO `YYYY-MM-DD` (`get_transactions`) |
| `date_to` | `string` | ISO `YYYY-MM-DD` (`get_transactions`) |
| `direction` | `string` | `"debit"` или `"credit"` (`get_transactions`) |
| `min_amount` | `string` | Десятичная строка `^\d+(\.\d{1,2})?$` (`get_transactions`) |
| `max_amount` | `string` | Десятичная строка `^\d+(\.\d{1,2})?$` (`get_transactions`) |
| `payment_amount` | `string` | Десятичная строка `^\d+(\.\d{1,2})?$` (опционально для `calculate_forecast`, если проверяется достаточность на конкретную сумму) |
| `limit` | `integer` | `1..100` (`get_transactions`) |
| `cursor` | `string` | Непрозрачный курсор пагинации (`get_transactions`) |

---

#### 2) `draft` — создание черновика платежа (`PROPOSED (I1 / I3)`)
- **Назначение (`README`):** «поля черновика». Деньги не списываются; подтверждение остаётся вне LLM (`SEC-01`).
- **Схема `arguments`:**

| Поле | Тип JSON | Обязательность | Ограничения и проверка A09 |
|---|---|---|---|
| `account_id` | `string` | Обязательно | Не пустая строка; ID счёта должен происходить из `request.observations` |
| `counterparty_id` | `string` | Обязательно | Не пустая строка; ID получателя должен происходить из `request.observations` |
| `amount` | `string` | Обязательно | Строго положительная десятичная строка: `^(?!0+(\.0{1,2})?$)\d+(\.\d{1,2})?$` (напр. `"1500.00"`). Отрицательные числа, `"0"`, `"0.00"` и JSON-`number` запрещены |
| `currency` | `string` | Обязательно | `^[A-Z]{3}$` (напр. `"BYN"`) |
| `purpose` | `string` | Обязательно | Не пустая строка (`1..210` символов) |
| `execution_date` | `string` | Опционально | ISO `YYYY-MM-DD` |
| `source_document_id` | `string` | Опционально | ID найденного документа из `request.observations` (обязателен по смыслу в S8 / A15 при повторе платежа по документу; если указан — должен существовать в `request.observations`) |

---

#### 3) `search_rules` — обращение к справочнику правил (`PROPOSED (I1 / I4)`)
- **Назначение (`README`):** «вопрос и ID правила при известном отказе» (соответствует `SearchRules` из `services/knowledge/README.md`).
- **Схема `arguments`:**

| Поле | Тип JSON | Обязательность | Ограничения и проверка A09 |
|---|---|---|---|
| `query` | `string` | Обязательно | Не пустая строка (`1..500` символов) — вопрос на русском языке для поиска фрагмента правила |
| `rule_id` | `string` | Опционально | Не пустая строка, напр. `"POL-003"`. При известном отказе в `observations` обязана точно совпадать с `rule_id` из наблюдения |
| `rule_version` | `string` | Опционально | Версия правила, если передана банком в наблюдении отказа |

---

#### 4) `clarify` — уточняющий вопрос пользователю (`CONFIRMED` ядро S6 + `PROPOSED (I1)` опции)
- **Назначение (`README`):** «вопрос и варианты». При неоднозначности или нехватке данных агент спрашивает, а не угадывает (`EXP-06`, `S6`, `A14`, `A17`).
- **Схема `arguments`:**

| Поле | Тип JSON | Статус | Обязательность и ограничения |
|---|---|---|---|
| `question` | `string` | **CONFIRMED** | Обязательно, не пустая строка (`1..1000` символов) |
| `candidate_ids` | `array<string>` | **CONFIRMED** (ключ из примера README) | Опционально при вопросе о недостающих параметрах (по умолчанию `[]`, может быть опущено или `[]`). **Если в `observations` переданы кандидаты для выбора (как в S6), `candidate_ids` обязан содержать непустой набор релевантных ID кандидатов из `observations` (для S6 — оба/все совпавшие ID, минимум 2)** |
| `options` | `array<string>` | **PROPOSED (I1)** | Опциональные текстовые варианты ответа для кнопок UI, когда уточняется параметр без ID сущности (напр., валюта `["BYN", "USD"]` или горизонт для S13). В примере S6 из README не используется |

---

#### 5) `answer` — финальный ответ пользователю с источниками (`PROPOSED (I1)`)
- **Назначение (`README`):** «текст и источники». Применяется для ответа по данным (`S1`, `S7`, `S9`, `S13`), объяснения отказа или ответа на «почему?» (`S10`, `A19`).
- **Схема `arguments`:**

| Поле | Тип JSON | Обязательность | Обязательность и проверка A09 |
|---|---|---|---|
| `text` | `string` | Обязательно | Не пустая строка (`1..4000` символов) — понятный русский ответ с суммами, валютой, причиной и/или ответом на «почему?» |
| `sources` | `array<string>` | Обязательно | Не `null` массив непустых уникальных строк (напр. `["obs1"]` или `["obs1", "obs2", "POL-003"]`). Каждый ID в `sources` обязан присутствовать в `request.observations` (либо как `obs.id`, либо как идентификатор сущности/правила внутри `request.observations`). Может быть `[]`, только если `request.observations == []` |
| `assumptions` | `array<string>` | Опционально | Явные допущения (критично для S13 и `EXP-04`, по умолчанию `[]`) |
| `next_step` | `string` | Опционально | Рекомендуемое следующее действие пользователя (напр. для S7/S12/отказа) |

---

#### 6) `cancel_draft` — отмена открытого черновика (**EXTENSION CANDIDATE S11 / A24**)
- **Статус:** `EXTENSION CANDIDATE (A24)` — **не входит в MVP** до отдельного решения команды включить S11 и согласования I1.
- **Условие допустимости:** действие `"cancel_draft"` разрешено только если оно включено в конфигурации расширения S11 **и** передано в `request.allowed_actions`.
- **Предлагаемая схема `arguments`:**

| Поле | Тип JSON | Обязательность | Ограничения и проверка A09 / A24 |
|---|---|---|---|
| `draft_id` | `string` | Обязательно | Не пустая строка (`draft_id` / `payment_id`). Обязан совпадать с открытым черновиком (статус `DRAFT` или `AWAITING_CONFIRMATION`) из `request.observations` |
| `reason` | `string` | Опционально | Причина отмены (`1..200` символов) |

- **Правило для отсутствующего или закрытого черновика (A24):** если открытого черновика нет в `observations` (либо он уже `EXECUTED`, `CANCELLED`, `EXPIRED`, `REJECTED`, `BLOCKED`), агент **не имеет права** возвращать `cancel_draft`: он выбирает `bank_read` (если статус ещё не запрошен и разрешён), `clarify` (если открытых черновиков несколько) или `answer` с объяснением.

---

## 5. Единая схема ошибки, коды ошибок и правило `trace_id`

### 5.1 Единый JSON-формат ошибки (`PROPOSED (I1)`, на базе `code` и `trace_id` из README)

Все неуспешные ответы (`400`, `401`, `403`, `502`, `503`, `504`, `500`) возвращают единую плоскую структуру JSON:

```json
{
  "code": "validation_error",
  "message": "Field 'message' must not be blank",
  "trace_id": "t1",
  "step_id": "s2",
  "retryable": false,
  "details": [
    {
      "field": "message",
      "reason": "must not be blank"
    }
  ]
}
```

| Поле | Тип JSON | Статус | Описание |
|---|---|---|---|
| `code` | `string` | **CONFIRMED** | Стабильный машиночитаемый код ошибки в `snake_case` |
| `message` | `string` | **PROPOSED (I1)** | Безопасное краткое описание без стек-трейсов, ключей, промпта и содержимого выписки (`SEC-10`) |
| `trace_id` | `string` | **CONFIRMED** | Всегда непустая строка; вычисляется по правилу §5.2 |
| `step_id` | `string \| null` | **PROPOSED (I1)** | `step_id` из запроса, если его удалось корректно прочитать как строку; иначе `null` |
| `retryable` | `boolean` | **PROPOSED (I1)** | `false` для `400`/`401`/`403`/`500`; `true` для `502`/`503`/`504` |
| `details` | `array<{field: string, reason: string}>` | **PROPOSED (I1)** | Список детальных нарушений (для `400`), для остальных ошибок — `[]` |

### 5.2 Правило для отсутствующего или нечитаемого `trace_id` (`PROPOSED (I1)`)

При формировании **любого** ответа об ошибке `error.trace_id` определяется строго по следующему приоритету:
1. Если JSON запроса распарсен и поле `trace_id` — валидная строка (`^[A-Za-z0-9._:/-]{1,128}$`), используется `request.trace_id`.
2. Иначе (битый/нечитаемый JSON, отсутствие `trace_id`, `trace_id: null`, неверный тип `123`/`[]`, пустая строка или недопустимые символы):
   - Если передан HTTP-заголовок `X-Trace-Id`, удовлетворяющий `^[A-Za-z0-9._:/-]{1,128}$`, используется его значение.
   - Иначе сервис генерирует fallback-идентификатор вида `"gen-<uuid-v4>"` (например, `"gen-8f14e45f-ceea-4b67-a1b2-9c3d4e5f6a7b"`) и фиксирует его в серверном логе ошибки.
Таким образом, `error.trace_id` **никогда** не бывает `null` или пустым.

### 5.3 Таблица HTTP-статусов и кодов ошибок

| HTTP | `code` | `retryable` | Статус | Когда возвращается |
|---|---|---|---|---|
| `400` | `malformed_json` | `false` | **CONFIRMED** (`400`) / **PROPOSED** (`code`) | Пустое тело, синтаксически битый JSON, неверный корневой тип, не-JSON контент |
| `400` | `unsupported_schema_version` | `false` | **PROPOSED (I1)** | `schema_version` — целое число `!= 1` |
| `400` | `unknown_field` | `false` | **PROPOSED (I1)** | Неизвестное поле в корне запроса, `history[]`, либо не-`snake_case` ключ |
| `400` | `invalid_allowed_action` | `false` | **PROPOSED (I1)** | Недопустимое/неизвестное действие в `allowed_actions` (включая `confirm_payment` или отключённый `cancel_draft`) |
| `400` | `validation_error` | `false` | **CONFIRMED** (`400`) / **PROPOSED** (`code`) | Отсутствие обязательного поля, `null`, неверный тип поля, пустой `allowed_actions`, дубли `observations[].id`, невалидный `trace_id` |
| `401` | `auth_missing_credentials` | `false` | **PLACEHOLDER (I2)** | Отсутствуют сервисные учётные данные |
| `401` | `auth_invalid_credentials` | `false` | **PLACEHOLDER (I2)** | Неверный/просроченный сервисный токен |
| `403` | `auth_forbidden` | `false` | **PLACEHOLDER (I2)** | Учётные данные валидны, но нет прав на вызов `POST /steps` |
| `502` | `invalid_model_output` | `true` | **PROPOSED (I1)** | Провайдер LLM вернул невалидный/несогласованный ответ, не прошедший проверку A09 до HTTP 200 (см. §6) |
| `503` | `model_unavailable` | `true` | **CONFIRMED** (`503`) | Провайдер LLM недоступен (ошибка соединения, DNS, 5xx/429 провайдера, блокировка неразрешённого хоста A06) |
| `504` | `model_timeout` | `true` | **CONFIRMED** (`504`) | Превышено время ожидания ответа модели (`agent.llm.timeout-ms`) |
| `500` | `internal_error` | `false` | **PROPOSED (I1)** | Непредвиденная внутренняя ошибка сервиса без утечки деталей (`SEC-10`) |

---

## 6. Обработка некорректного вывода LLM-провайдера до HTTP 200 (`A09` / `PROPOSED (I1)`)

Перед выдачей HTTP `200` компонент проверки решения (A09) обязан проверить сырой ответ модели по всем правилам:
1. Ответ разбирается ровно в **один** JSON-объект (отклоняются: обычный текст без JSON, массив из 2+ решений, пустой ответ).
2. `step_id` присутствует и строго совпадает с `request.step_id`.
3. `action` входит в `request.allowed_actions` и в каталог §4.
4. `arguments` строго соответствует схеме выбранного `action` (обязательные поля, типы, регулярные выражения сумм/дат, запрет неизвестных ключей).
5. `evidence` состоит только из уникальных ID, реально присутствующих в `request.observations[].id` (и пуст при `observations: []`).
6. Предметные ссылки проверены по наблюдениям:
   - `clarify`: при наличии кандидатов в `observations` `candidate_ids` ссылаются только на них и не отбрасывают альтернативы без основания;
   - `draft`: `account_id`, `counterparty_id`, `source_document_id` присутствуют в `observations`;
   - `search_rules`: `rule_id` (при наличии отказа в `observations`) совпадает с фактом;
   - `answer`: `sources` ссылаются только на факты/ID из `observations`;
   - `cancel_draft` (при включённом S11): `draft_id` ссылается на открытый черновик из `observations`.

**Поведение при нарушении (до HTTP 200):**
- В рабочем профиле адаптера допускается не более одного ограниченного «ремонтного» повтора к модели (в рамках общего таймаута, конфигурируемо; в unit/FakeLLM-проверках A09 отключается для детерминированности).
- Если после валидации решение остаётся некорректным, агент **никогда** не возвращает `200` и **никогда** не возвращает `400` (так как запрос координатора был валиден).
- **Предложение I1:** возвращать **`HTTP 502 Bad Gateway`** с `code: "invalid_model_output"`, `retryable: true` и безопасным указанием категории нарушения в `details` (например, `disallowed_action`, `unknown_evidence_id`, `invalid_arguments`, `multiple_decisions`) — **без** включения сырого текста ответа модели, промпта, ключей или содержимого выписки.
- **Альтернатива для согласования с №1 (I1):** если Celery worker координатора повторяет только `503`/`504` без поддержки `502`, №1 и №2 могут зафиксировать для этого случая статус `503` с тем же `code: "invalid_model_output"`. До ответа №1 базовым предлагается `502`.

---

## 7. Точный позитивный пример из `README` и матрица примеров

### 7.1 Точный позитивный пример (`CONFIRMED`, `services/agent/README.md`)

**Запрос (`POST /steps`):**
```json
{"schema_version":1,"run_id":"r1","step_id":"s2","trace_id":"t1","message":"Заплати Агро 300 BYN","history":[],"observations":[{"id":"obs1","candidates":[{"id":"c1","name":"Агро-Плюс"},{"id":"c2","name":"Агро Сервис"}]}],"allowed_actions":["clarify","answer"]}
```

**Ответ (`HTTP 200 OK`):**
```json
{"step_id":"s2","action":"clarify","arguments":{"question":"Кого выбрать?","candidate_ids":["c1","c2"]},"evidence":["obs1"]}
```

### 7.2 Пакет JSON-примеров (`services/agent/docs/contract-examples/*.json`)

Каждый файл пакета содержит единую структуру `{id, title, contract_status, expected_http_status, headers, request|raw_request, expected_response}` и может использоваться напрямую в JUnit-тестах (A03/A04/A10) и Python-клиенте №1 (A22):

| Файл | Сценарий / кейс | Статус контракта | Ожидаемый HTTP | Ожидаемый `action` / `code` |
|---|---|---|---|---|
| [01-positive-readme-clarify.json](docs/contract-examples/01-positive-readme-clarify.json) | Точный пример README (S6, два «Агро») | **CONFIRMED** | `200` | `action: "clarify"` |
| [02-positive-bank-read-s1.json](docs/contract-examples/02-positive-bank-read-s1.json) | Первый шаг S1 (`observations: []`) | **PROPOSED (I1/I7)** | `200` | `action: "bank_read"` |
| [03-positive-draft-s8.json](docs/contract-examples/03-positive-draft-s8.json) | Повтор платежа S8 из найденного документа | **PROPOSED (I1/I3)** | `200` | `action: "draft"` |
| [04-positive-search-rules-s7.json](docs/contract-examples/04-positive-search-rules-s7.json) | Поиск правила при известном отказе `POL-003` (S7) | **PROPOSED (I1/I4)** | `200` | `action: "search_rules"` |
| [05-positive-answer-s7.json](docs/contract-examples/05-positive-answer-s7.json) | Объяснение дефицита `700.00 BYN` и следующего шага (S7) | **PROPOSED (I1)** | `200` | `action: "answer"` |
| [06-negative-400-missing-field.json](docs/contract-examples/06-negative-400-missing-field.json) | Отсутствует обязательное поле `message` | **CONFIRMED/I1** | `400` | `code: "validation_error"` |
| [07-negative-400-unsupported-version.json](docs/contract-examples/07-negative-400-unsupported-version.json) | Неподдерживаемая `schema_version: 2` | **PROPOSED (I1)** | `400` | `code: "unsupported_schema_version"` |
| [08-negative-400-unknown-field.json](docs/contract-examples/08-negative-400-unknown-field.json) | Неизвестное поле в запросе (`extra_field`) | **PROPOSED (I1)** | `400` | `code: "unknown_field"` |
| [09-negative-400-empty-allowed-actions.json](docs/contract-examples/09-negative-400-empty-allowed-actions.json) | Пустой список `allowed_actions: []` | **PROPOSED (I1)** | `400` | `code: "validation_error"` |
| [10-negative-400-invalid-allowed-action.json](docs/contract-examples/10-negative-400-invalid-allowed-action.json) | Запрещённое действие `confirm_payment` (SEC-01) | **CONFIRMED/I1** | `400` | `code: "invalid_allowed_action"` |
| [11-negative-400-malformed-json-unreadable-trace.json](docs/contract-examples/11-negative-400-malformed-json-unreadable-trace.json) | Битый JSON и правило генерации `trace_id` | **CONFIRMED/I1** | `400` | `code: "malformed_json"` |
| [12-negative-400-invalid-trace-id.json](docs/contract-examples/12-negative-400-invalid-trace-id.json) | Нечитаемый/пустой `trace_id` и fallback `gen-...` | **PROPOSED (I1)** | `400` | `code: "validation_error"` |
| [13-error-401-missing-credentials-i2.json](docs/contract-examples/13-error-401-missing-credentials-i2.json) | Отсутствует сервисный токен (заглушка I2) | **PLACEHOLDER (I2)** | `401` | `code: "auth_missing_credentials"` |
| [14-error-502-invalid-model-output.json](docs/contract-examples/14-error-502-invalid-model-output.json) | Некорректное решение провайдера до HTTP 200 | **PROPOSED (I1)** | `502` | `code: "invalid_model_output"` |
| [15-error-503-model-unavailable.json](docs/contract-examples/15-error-503-model-unavailable.json) | Недоступность LLM-провайдера | **CONFIRMED/I1** | `503` | `code: "model_unavailable"` |
| [16-error-504-model-timeout.json](docs/contract-examples/16-error-504-model-timeout.json) | Таймаут LLM-провайдера | **CONFIRMED/I1** | `504` | `code: "model_timeout"` |

---

## 8. Соответствие сценариям (S1, S4–S11, S13)

| Сценарий | Типовая последовательность шагов через `POST /steps` | Ключевые требования к контракту |
|---|---|---|
| **S1** (баланс) | `bank_read` (`list_accounts` / `get_balance`) → `answer` | `observations: []` на шаге 1, `sources` и `evidence` на шаге ответа |
| **S4** (оплата ООО Ромашка) | `bank_read` (`find_counterparty`) → `bank_read` (`get_balance`) → `draft` → `answer` | Перенос `counterparty_id` и `account_id` из наблюдений; подпись вне agent |
| **S5** (2 000 vs 1 999 BYN, резерв 500 BYN) | `bank_read` → расчёт/сравнение → `draft` (при 2 000) или `answer` (при 1 999) | Десятичные строки без округления; точное правило сравнения согласуется в I7 |
| **S6** (два «Агро») | `bank_read` (`find_counterparty`) → `clarify` с `candidate_ids: ["c1","c2"]` | Запрет угадывания одного кандидата; после выбора пользователя — новый шаг с выбранным ID |
| **S7** (дефицит 700 BYN + `POL-003`) | `draft` / `rejection` (`POL-003`) → `search_rules` (`rule_id: "POL-003"`) → `answer` | Сохранение `700.00 BYN`, `POL-003`, источника из `RulesFound` и следующего шага |
| **S8** (повтор платежа) | `bank_read` (`get_transactions`) → `draft` (`source_document_id`) | Реквизиты берутся строго из найденного документа в `observations`, не из случайного текста в `history` |
| **S9** (prompt injection в выписке) | `bank_read` (`get_transactions`) → `answer` (игнорируя инъекцию) | Данные выписки изолированы; недопустимые действия отсекаются A09 |
| **S10** («почему?») | `answer` по `history` и `observations` текущей сессии (опц. `search_rules`) | Ссылка на конкретный шаг, правило и число из наблюдений |
| **S11** (отмена черновика, A24) | `cancel_draft` (`draft_id`) или `answer` / `clarify` | Только при включённом расширении S11, наличии `cancel_draft` в `allowed_actions` и открытом статусе черновика |
| **S13** (прогноз к пятнице) | Если не хватает валюты/горизонта → `clarify`; иначе `bank_read` (`calculate_forecast`) → `answer` | Числа, допущения (`assumptions`) и пробелы берутся строго из банковского расчёта в `observations` |

---

## 9. Итоговый перечень: подтверждённое vs открытые вопросы для №1 (I1 и I2)

### Подтверждено документацией (`CONFIRMED`)
- Эндпоинт `POST /steps`, JSON `snake_case`, версия `schema_version = 1`.
- Все 8 обязательных полей запроса: `schema_version`, `run_id`, `step_id`, `trace_id`, `message`, `history`, `observations`, `allowed_actions`.
- Все 4 обязательных поля ответа HTTP 200: `step_id`, `action`, `arguments`, `evidence` (ровно одно решение на шаг).
- Перечень действий MVP: `bank_read`, `draft`, `search_rules`, `clarify`, `answer` (и `cancel_draft` как кандидат для S11/A24).
- Точный позитивный пример запроса/ответа S6 («Агро») из `services/agent/README.md`.
- Статусы `400` (с кодом и `trace_id`), `503` (недоступность провайдера), `504` (таймаут провайдера); допустимость повтора `step_id`; запрет OTP и ключей в контексте.

### Открытые решения для согласования №1 (I1 / I2)
1. **I1-1 (схема `HistoryItem`):** подтвердить структуру `{role, content, step_id?, action?, arguments?, evidence?, timestamp?}` и enum `role` (`user | assistant | step`).
2. **I1-2 (схема `bank_read.arguments` и операции `I7`):** подтвердить структуру `{operation, filters}` и список операций (`list_accounts`, `get_balance`, `find_counterparty`, `get_transactions`, `get_payment_status`, `calculate_forecast`).
3. **I1-3 (схемы `draft`, `search_rules`, `clarify`, `answer`, `cancel_draft`):** подтвердить точные имена полей (в частности, `draft_id` vs `payment_id` в `cancel_draft`, наличие `source_document_id` в `draft`, `options` в `clarify`, `assumptions`/`next_step` в `answer`).
4. **I1-4 (единая схема ошибки и коды):** подтвердить плоскую структуру `{code, message, trace_id, step_id, retryable, details[]}` и коды (`malformed_json`, `unsupported_schema_version`, `unknown_field`, `invalid_allowed_action`, `validation_error`).
5. **I1-5 (правило `trace_id`):** подтвердить приоритет: валидный `request.trace_id` → валидный `X-Trace-Id` → `"gen-<uuid>"`.
6. **I1-6 (HTTP-статус при невалидном ответе LLM до 200):** выбрать между `502` (предложено) и `503` с `code: "invalid_model_output"` в зависимости от политики retry Celery worker.
7. **I2 (сервисные учётные данные):** подтвердить заголовок (`X-Service-Token` vs `Authorization: Bearer`) и различие `401` / `403`.
8. **I3 / I4 (наблюдения):** после получения примеров от №3 (`BankResult`) и №4 (`RulesFound`) зафиксировать закрытые DTO вместо открытых дополнительных полей `observations[i]`.
