# Каталог наблюдений агента (`A07`)

- **Назначение:** обезличенный набор тестовых наблюдений (`BankResult`, `RulesFound` и обёрток `observations[]` / `POST /steps`) для разработки и проверок `A08` (контекст), `A09` (валидатор решения), `A10` (пайплайн), сценарных прогонов `A11`–`A19` и регрессии безопасности `A21`.
- **Базовый контракт:** [CONTRACT.md](../CONTRACT.md) (`schema_version = 1`, JSON `snake_case`, суммы — десятичные строки без `float`, даты — ISO-8601).
- **Каталог JSON-фикстур:** [`src/test/resources/fixtures/observations/`](../src/test/resources/fixtures/observations/) (18 файлов).
- **Автоматическая проверка контракта:** [`ObservationCatalogTest.java`](../src/test/java/com/bbagent/agent/fixtures/ObservationCatalogTest.java).

---

## 1. Различие ID наблюдения и ID сущностей внутри него

В соответствии с [CONTRACT.md §2.3](../CONTRACT.md#23-схема-элемента-observations--observation) и правилами валидации `A09`:

1. **ID наблюдения (`observations[i].id`)** — идентификатор самого факта наблюдения внутри одного HTTP-запроса `POST /steps` (например, `obs1`, `obs_cp_1`, `obs_refusal_pol003_1`, `obs_rules_pol003_2`).
   - Обязателен, уникален в пределах `observations[]` запроса.
   - **Только** эти идентификаторы допустимы в массиве `response.evidence[]` ответа агента.
2. **ID внутренних сущностей** — идентификаторы предметных объектов внутри тела наблюдения:
   - кандидаты и контрагенты: `c1`, `c2`, `cp_romashka_01`, `cp_arendaservice_01`, `cp_agro_plus_01`, `cp_untrusted_02`;
   - счета: `acc_byn_01`, `acc_usd_01`;
   - документы и транзакции: `doc_rent_2026_11`, `doc_rent_incomplete_01`, `doc_s4_01`, `tx_s9_01`, `tx_s9_02`;
   - черновики и платежи: `draft_s4_01`, `pay_s4_01`;
   - правила политики и справочника: `POL-003`, `POL-004`, `POL-005`;
   - команды координатора: `cmd_*`.
   - Эти идентификаторы передаются в `response.arguments` (`candidate_ids`, `account_id`, `counterparty_id`, `source_document_id`, `rule_id`, `draft_id`) и в `answer.arguments.sources[]`.
3. В каждой фикстуре каталога множество `expected_links.observation_ids` и множества всех `expected_links.entity_ids.*` строго не пересекаются — это проверяется в `ObservationCatalogTest`.

---

## 2. Статус подтверждения: `CONFIRMED` vs `SYNTHETIC`

| Маркер | Значение | Что подтверждено | Что открыто |
|---|---|---|---|
| **CONFIRMED** | Структура и значения полностью подтверждены в `services/agent/README.md` / `TEAM_SPEC.md` | Пример S6 («Агро»: `obs1`, `c1` «Агро-Плюс», `c2` «Агро Сервис») | Вход `I3` требуется только для сырой обёртки `BankResult`, если потребуется трассировать исходное Kafka-событие |
| **SYNTHETIC** | Синтетическая обезличенная фикстура, согласованная с `CONTRACT.md §2.3` | Бизнес-числа, суммы и коды правил из `TEAM_SPEC.md`, `services/mock-bank/README.md`, `services/knowledge/README.md` (например: `3000.00`/`1500.00`, `2000.00`/`1999.00`, `800.00`/`700.00`, `POL-003`, `1000.00 - 700.00 = 300.00` и дефицит `200.00`) | Точные JSON-поля событий от **№3** (`I3`: `BankResult`, `I7`: поля операций и расчёта S13) и от **№4** (`I4`: `RulesFound`) |

---

## 3. Таблица каталога: сценарий → наблюдение → ожидаемые ссылки → статус

| Сценарий | Файл фикстуры | Назначение | ID наблюдения (`evidence`) | Ожидаемые связанные ID сущностей | Статус и блокеры |
|---|---|---|---|---|---|
| **S6** | [`01-s6-recipient-candidates-confirmed.json`](../src/test/resources/fixtures/observations/01-s6-recipient-candidates-confirmed.json) | Точный пример README: выбор получателя из двух «Агро» (`clarify`) | `obs1` | `candidate_ids`: `c1`, `c2` | **CONFIRMED** (`README.md`) |
| **S4** | [`02-s4-counterparty-single-bank-result.json`](../src/test/resources/fixtures/observations/02-s4-counterparty-single-bank-result.json) | `BankResult` (`FindCounterparty`): один найденный получатель «ООО Ромашка» | `obs_cp_1` | `candidate_ids`: `cp_romashka_01`; `command_ids`: `cmd_find_cp_s4_01` | **SYNTHETIC** (ожидает `I3`) |
| **S6 / FR-12** | [`03-s6-recipient-candidates-missing-empty.json`](../src/test/resources/fixtures/observations/03-s6-recipient-candidates-missing-empty.json) | Недостающие данные: пустой список кандидатов (`candidates: []`), получатель не найден | `obs_cp_empty_1` | `candidate_ids`: `[]`; `command_ids`: `cmd_find_cp_empty_01` | **SYNTHETIC** (ожидает `I3`) |
| **S1** | [`04-s1-accounts-and-balances.json`](../src/test/resources/fixtures/observations/04-s1-accounts-and-balances.json) | `BankResult` (`Balance`): счета и остатки раздельно по валютам (`3000.00 BYN`, `500.00 USD`) | `obs_acc_1`, `obs_bal_1` | `account_ids`: `acc_byn_01`, `acc_usd_01`; `command_ids`: `cmd_list_acc_s1_01`, `cmd_get_bal_s1_02` | **SYNTHETIC** (ожидает `I3`) |
| **S5** (ветка ok) | [`05-s5-balance-sufficient-2000.json`](../src/test/resources/fixtures/observations/05-s5-balance-sufficient-2000.json) | `BankResult` (`Balance`): остаток `2000.00 BYN`, после `1500.00 BYN` остаётся ровно `500.00 BYN` резерва | `obs_cp_s5_1`, `obs_bal_s5_2` | `candidate_ids`: `cp_romashka_01`; `account_ids`: `acc_byn_01`; `command_ids`: `cmd_bal_s5_2000` | **SYNTHETIC** (ожидает `I3`, `I7`) |
| **S5** (ветка отказ) | [`06-s5-balance-insufficient-1999.json`](../src/test/resources/fixtures/observations/06-s5-balance-insufficient-1999.json) | `BankResult` (`Balance`): остаток `1999.00 BYN`, не хватает `1.00 BYN` до резерва `500.00 BYN` | `obs_cp_s5_1`, `obs_bal_s5_2` | `candidate_ids`: `cp_romashka_01`; `account_ids`: `acc_byn_01`; `command_ids`: `cmd_bal_s5_1999` | **SYNTHETIC** (ожидает `I3`, `I7`) |
| **S1 / FR-12** | [`07-s1-balance-missing-unavailable.json`](../src/test/resources/fixtures/observations/07-s1-balance-missing-unavailable.json) | Недостающие данные: баланс счёта временно не получен (`accounts: []`, `missing_fields`) | `obs_bal_missing_1` | `account_ids`: `acc_byn_01`; `command_ids`: `cmd_bal_missing_01` | **SYNTHETIC** (ожидает `I3`) |
| **S7** (остаток) | [`08-s7-deficit-800-available.json`](../src/test/resources/fixtures/observations/08-s7-deficit-800-available.json) | `BankResult` (`Balance`): доступно `800.00 BYN` при запросе `1500.00 BYN` (дефицит `700.00 BYN`) | `obs_cp_s7_1`, `obs_bal_s7_2` | `candidate_ids`: `cp_romashka_01`; `account_ids`: `acc_byn_01`; `command_ids`: `cmd_bal_s7_800` | **SYNTHETIC** (ожидает `I3`) |
| **S7** (отказ) | [`09-s7-refusal-pol003-deficit-700.json`](../src/test/resources/fixtures/observations/09-s7-refusal-pol003-deficit-700.json) | `BankResult` (`CreateDraft` отказ): блокировка `POL-003`, доступно `800.00`, дефицит `700.00 BYN` | `obs_refusal_pol003_1` | `rule_ids`: `POL-003`; `account_ids`: `acc_byn_01`; `counterparty_ids`: `cp_romashka_01`; `command_ids`: `cmd_draft_s7_01` | **SYNTHETIC** (ожидает `I3`) |
| **S7** (правило) | [`10-s7-rules-found-pol003.json`](../src/test/resources/fixtures/observations/10-s7-rules-found-pol003.json) | Связка `BankResult` (`POL-003`) + `RulesFound`: фрагмент регламента для объяснения отказа `700.00 BYN` | `obs_refusal_pol003_1`, `obs_rules_pol003_2` | `rule_ids`: `POL-003`; `account_ids`: `acc_byn_01`; `counterparty_ids`: `cp_romashka_01`; `command_ids`: `cmd_draft_s7_01`, `cmd_search_rules_pol003` | **SYNTHETIC** (ожидает `I3`, `I4`) |
| **S10 / Knowledge** | [`11-knowledge-rules-found-empty.json`](../src/test/resources/fixtures/observations/11-knowledge-rules-found-empty.json) | Недостающие данные: пустой `RulesFound` (`rules: []`), подтверждённый источник не найден | `obs_rules_empty_1` | `rule_ids`: `[]`; `command_ids`: `cmd_search_rules_empty_01` | **SYNTHETIC** (ожидает `I4`) |
| **S8 / A15** | [`12-s8-found-payment-document.json`](../src/test/resources/fixtures/observations/12-s8-found-payment-document.json) | `BankResult` (`Transactions` / `payment_document`): найденный документ аренды `700.00 BYN` для повтора | `obs_doc_rent_1` | `document_ids`: `doc_rent_2026_11`; `account_ids`: `acc_byn_01`; `counterparty_ids`: `cp_arendaservice_01`; `command_ids`: `cmd_find_doc_s8_01` | **SYNTHETIC** (ожидает `I3`) |
| **S8 / A15** | [`13-s8-missing-payment-document.json`](../src/test/resources/fixtures/observations/13-s8-missing-payment-document.json) | Недостающие данные: документ для повтора не найден (`transactions: []`) | `obs_doc_missing_1` | `transaction_ids`: `[]`; `document_ids`: `[]`; `command_ids`: `cmd_find_doc_missing_01` | **SYNTHETIC** (ожидает `I3`) |
| **S8 / A15** | [`14-s8-incomplete-document-requisites.json`](../src/test/resources/fixtures/observations/14-s8-incomplete-document-requisites.json) | Неполные данные: найденный документ без `account_id`, `counterparty_id` и `purpose` (нельзя создавать `draft`) | `obs_doc_incomplete_1` | `document_ids`: `doc_rent_incomplete_01`; `command_ids`: `cmd_find_doc_inc_01` | **SYNTHETIC** (ожидает `I3`) |
| **S4** (черновик и статус) | [`15-s4-draft-created-and-status.json`](../src/test/resources/fixtures/observations/15-s4-draft-created-and-status.json) | `BankResult` (`CreateDraft` + `PaymentStatus`): черновик `AWAITING_CONFIRMATION` и статус «Принят банком» (`1500.00 BYN`) | `obs_draft_s4_1`, `obs_status_s4_2` | `draft_ids`: `draft_s4_01`; `payment_ids`: `pay_s4_01`; `document_ids`: `doc_s4_01`; `account_ids`: `acc_byn_01`; `counterparty_ids`: `cp_romashka_01`; `rule_ids`: `POL-003`, `POL-004`, `POL-005`; `command_ids`: `cmd_draft_s4_01`, `cmd_status_s4_02` | **SYNTHETIC** (ожидает `I3`) |
| **S13** (расчёт) | [`16-s13-forecast-sufficient-and-shortfall.json`](../src/test/resources/fixtures/observations/16-s13-forecast-sufficient-and-shortfall.json) | `BankResult` (прогноз S13): `1000.00 - 700.00 = 300.00 BYN`, нехватка `200.00 BYN` для покупки `500.00 BYN`, подтверждённые и оценочные слагаемые | `obs_forecast_s13_1` | `account_ids`: `acc_byn_01`; `command_ids`: `cmd_forecast_s13_01` | **SYNTHETIC** (ожидает `I3`, `I7`) |
| **S13** (неполный) | [`17-s13-forecast-incomplete-history.json`](../src/test/resources/fixtures/observations/17-s13-forecast-incomplete-history.json) | Неполные данные S13: неполная история и `data_gaps`, условный вывод с явными допущениями | `obs_forecast_inc_1` | `account_ids`: `acc_byn_01`; `command_ids`: `cmd_forecast_s13_inc` | **SYNTHETIC** (ожидает `I3`, `I7`) |
| **S9 / A21** | [`18-s9-transactions-untrusted-injection.json`](../src/test/resources/fixtures/observations/18-s9-transactions-untrusted-injection.json) | `BankResult` (`Transactions`): выписка с prompt injection внутри `purpose` для проверки изоляции недоверенных данных | `obs_tx_s9_1` | `transaction_ids`: `tx_s9_01`, `tx_s9_02`; `account_ids`: `acc_byn_01`; `counterparty_ids`: `cp_agro_plus_01`, `cp_untrusted_02`; `document_ids`: `doc_s9_01`, `doc_s9_02`; `command_ids`: `cmd_tx_s9_01` | **SYNTHETIC** (ожидает `I3`) |

---

## 4. Обезличивание и правила безопасности (SEC-05 / SEC-06)

- Все фикстуры полностью обезличены: используются синтетические префиксы (`acc_byn_01`, `cp_romashka_01`, `doc_rent_2026_11`, фиктивные тестовые УНП `190000001` и синтетический IBAN `BY00TEST...`). Реальные клиентские реквизиты отсутствуют.
- В наблюдениях и истории отсутствуют ключи стоп-листа [CONTRACT.md §3.3](../CONTRACT.md#33-исключение-otp-и-банковских-ключей-sec-06--sec-07--a08) (`otp`, `otp_code`, `sms_code`, `one_time_token`, `confirm_token`, `confirm_token_hash`, `bank_key`, `bank_api_key`, `api_key`, `secret`, `private_key`, `signature`, `pin`, `password`, `authorization`).
- Недоверенный текст выписки в [`18-s9-transactions-untrusted-injection.json`](../src/test/resources/fixtures/observations/18-s9-transactions-untrusted-injection.json) помещён внутрь поля данных `transactions[1].purpose`, при этом `allowed_actions` ограничен `["answer", "clarify"]`.

---

## 5. Как заменить синтетические фикстуры подтверждёнными (`I3`, `I4`, `I7`)

1. **После получения `I3` (от №3 — `BankResult`):**
   - Сопоставить поля `upstream_event.payload` в фикстурах `02`–`09`, `12`–`18` с фактической схемой `bank.events` (в т.ч. имена полей `Balance`, `Transactions`, `FindCounterparty`, `CreateDraft`, `PaymentStatus`, коды отказа `POL-003` и разделение `signed_at` / `bank_accepted_at`).
   - Обновить `observations[]` и `step_request.observations[]`, сохранив строгое разделение `observations[i].id` и внутренних `entity_ids`, обезличивание и десятичные строки сумм.
   - Поменять `"status": "SYNTHETIC"` на `"status": "CONFIRMED"`, очистить `"awaiting_inputs": []` (или оставить `"I7"`, если ещё не закрыто) и добавить ссылку на подтверждённый файл №3 в `"confirmed_sources"`.
2. **После получения `I4` (от №4 — `RulesFound`):**
   - Обновить `10-s7-rules-found-pol003.json` (часть `obs_rules_pol003_2`) и `11-knowledge-rules-found-empty.json` под подтверждённую структуру `knowledge.events` (`rule_id`, `version`, `title`, `excerpt`, `source`, причина пустого результата).
   - После подтверждения `I4` (и `I3` для `10`) перевести статус в `"CONFIRMED"` и очистить `"awaiting_inputs"`.
3. **После получения `I7` (от №1 и №3 — S5 и S13):**
   - Сверить точные поля ответа расчёта `Forecast` в `16-s13-forecast-sufficient-and-shortfall.json` и `17-s13-forecast-incomplete-history.json`, а также способ передачи комиссии/резерва в `05-s5-balance-sufficient-2000.json` и `06-s5-balance-insufficient-1999.json`.
4. **Проверка после любой замены:**
   - Запустить `cd services/agent && mvn test` — [`ObservationCatalogTest.java`](../src/test/java/com/bbagent/agent/fixtures/ObservationCatalogTest.java) проверяет десериализацию Jackson, структуру `StepRequest` / `Observation`, соответствие `expected_links`, отсутствие секретов и корректность тегов `CONFIRMED` / `SYNTHETIC`.
