from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from app.errors import BankError
from app.mx.domain import REASONS, STAGES, Status, utc_text
from app.mx.engine import CURRENCY_ALPHA
from app.store import (
    STATUS_ACCEPTED,
    STATUS_DRAFT,
    STATUS_EXECUTED,
    STATUS_READY,
    STATUS_REJECTED,
    STATUS_SECOND_SIGNATURE,
    BankStore,
    _json,
    format_money,
)

ALPHA_TO_NUMERIC_CCY = {alpha: code for code, alpha in CURRENCY_ALPHA.items()}


def _iso_date(value: str | None, fallback: str) -> str:
    if not value:
        return fallback
    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%Y %H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return fallback


def _doc_date_str(iso_day: str) -> str:
    return date.fromisoformat(iso_day).strftime("%d.%m.%Y")


def _load_owner_map() -> dict[str, int]:
    raw = os.getenv("BANK_OWNER_CLIENT_MAP", "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return {str(k): int(v) for k, v in parsed.items()}
    except (AttributeError, json.JSONDecodeError, TypeError, ValueError):
        return {}


class KafkaCommandProcessor:
    """Executes Kafka `bank.commands` atomically against `BankStore` and emits `BankResult` to outbox."""

    def __init__(self, store: BankStore) -> None:
        self.store = store

    def resolve_owner_client_id(self, owner_id: str | None) -> int:
        if not owner_id or not str(owner_id).strip():
            raise BankError(400, "OWNER_ID_REQUIRED", "Отсутствует owner_id")
        owner_str = str(owner_id).strip()
        if owner_str.isdigit():
            cid = int(owner_str)
            if cid not in self.store.clients:
                raise BankError(404, "CLIENT_NOT_FOUND", f"Клиент с id={cid} не найден")
            return cid
        owner_map = _load_owner_map()
        if owner_str in owner_map and owner_map[owner_str] in self.store.clients:
            return owner_map[owner_str]
        parts = owner_str.split(":", 2)
        if len(parts) == 3 and parts[0] == "client" and parts[1].isascii() and parts[1].isdecimal() and parts[2]:
            client_id = int(parts[1])
            if client_id in self.store.clients:
                return client_id
        raise BankError(403, "BANK_CLIENT_FORBIDDEN", "Владелец не привязан к банковскому клиенту")

    def process_envelope(self, envelope: dict[str, Any]) -> dict[str, Any]:
        cmd_type = str(envelope.get("type") or "")
        run_id = str(envelope.get("run_id") or uuid4().hex)
        trace_id = str(envelope.get("trace_id") or run_id)
        payload = envelope.get("payload")
        if not isinstance(payload, dict):
            payload = {}
        command_id = str(payload.get("command_id") or envelope.get("event_id") or uuid4().hex)

        with self.store._transaction() as db:
            existing = db.execute(
                "SELECT response_envelope FROM kafka_processed_commands WHERE command_id = ?",
                (command_id,),
            ).fetchone()
            if existing is not None:
                return json.loads(existing["response_envelope"])

            try:
                result_payload = self._dispatch(
                    db, cmd_type, command_id, run_id, trace_id, payload
                )
            except BankError as exc:
                result_payload = self._error_payload(cmd_type, command_id, exc)

            out_envelope = self.store.mx.enqueue_outbox_event(
                db,
                run_id=run_id,
                trace_id=trace_id,
                causation_id=command_id,
                payload=result_payload,
            )
            db.execute(
                """INSERT INTO kafka_processed_commands(command_id, operation, run_id, processed_at, response_envelope)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    command_id,
                    cmd_type or "Unknown",
                    run_id,
                    utc_text(datetime.now(UTC)),
                    _json(out_envelope),
                ),
            )
            return out_envelope

    def _error_payload(self, cmd_type: str, command_id: str, exc: BankError) -> dict[str, Any]:
        if cmd_type in ("CreateDraft", "EditDraft", "CancelDraft"):
            return {
                "command_id": command_id,
                "operation": cmd_type,
                "status": "REJECTED",
                "rejection_reasons": [{"rule_id": exc.code, "reason": exc.message}],
            }
        if cmd_type == "FindCounterparty":
            return {
                "command_id": command_id,
                "operation": "FindCounterparty",
                "status": "ERROR",
                "candidates": [],
                "reason": exc.message,
            }
        if cmd_type == "Transactions":
            return {
                "command_id": command_id,
                "operation": "Transactions",
                "status": "ERROR",
                "transactions": [],
                "reason": exc.message,
            }
        if cmd_type == "Forecast":
            return {
                "command_id": command_id,
                "operation": "Forecast",
                "status": "ERROR",
                "account_id": "unknown",
                "currency": "BYN",
                "data_gaps": [exc.message],
                "reason": exc.message,
            }
        if cmd_type == "PaymentStatus":
            return {
                "command_id": command_id,
                "operation": "PaymentStatus",
                "status": "REJECTED",
                "payment_id": "unknown",
                "draft_version": 1,
                "state_version": 1,
                "display_status": "Отклонён",
                "reason": exc.message,
                "reason_code": exc.code,
            }
        return {
            "command_id": command_id,
            "operation": "Balance",
            "status": "ERROR",
            "reason": exc.message,
        }

    def _dispatch(
        self,
        db: sqlite3.Connection,
        cmd_type: str,
        command_id: str,
        run_id: str,
        trace_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        client_id = self.resolve_owner_client_id(payload.get("owner_id"))
        if cmd_type == "Balance":
            return self._handle_balance(db, client_id, command_id, payload.get("filters") or {})
        if cmd_type == "FindCounterparty":
            return self._handle_find_counterparty(
                client_id, command_id, payload.get("filters") or {}
            )
        if cmd_type == "Transactions":
            return self._handle_transactions(
                db, client_id, command_id, payload.get("filters") or {}
            )
        if cmd_type == "Forecast":
            return self._handle_forecast(db, client_id, command_id, payload.get("filters") or {})
        if cmd_type == "CreateDraft":
            return self._handle_create_draft(
                db, client_id, command_id, run_id, trace_id, payload.get("arguments") or {}
            )
        if cmd_type == "EditDraft":
            return self._handle_edit_draft(db, client_id, command_id, payload)
        if cmd_type == "CancelDraft":
            return self._handle_cancel_draft(db, client_id, command_id, payload)
        if cmd_type == "PaymentStatus":
            return self._handle_payment_status(db, client_id, command_id, payload)
        raise BankError(400, "UNSUPPORTED_COMMAND", f"Неизвестная команда банка: {cmd_type}")

    def _client_accounts_summary(
        self, db: sqlite3.Connection, client_id: int, currency_filter: str | None = None
    ) -> list[dict[str, Any]]:
        rows = db.execute(
            "SELECT account_number, currency_code, balance FROM accounts WHERE client_id = ? ORDER BY account_number",
            (client_id,),
        ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            ccy_code = str(row["currency_code"])
            alpha = CURRENCY_ALPHA.get(ccy_code, "BYN")
            if currency_filter and alpha != currency_filter.upper():
                continue
            bal = Decimal(row["balance"])
            avail = Decimal(self.store._account_available(db, row["account_number"]))
            res = max(Decimal("0.00"), bal - avail)
            items.append(
                {
                    "account_id": row["account_number"],
                    "iban": row["account_number"],
                    "currency": alpha,
                    "balance": format_money(bal),
                    "available": format_money(avail),
                    "reserved": format_money(res),
                }
            )
        return items

    def _handle_balance(
        self,
        db: sqlite3.Connection,
        client_id: int,
        command_id: str,
        filters: dict[str, Any],
    ) -> dict[str, Any]:
        account_id = filters.get("account_id")
        currency = filters.get("currency")
        if account_id:
            row = db.execute(
                "SELECT account_number, client_id, currency_code, balance FROM accounts WHERE account_number = ?",
                (account_id,),
            ).fetchone()
            if row is None or int(row["client_id"]) != client_id:
                raise BankError(404, "ACCOUNT_NOT_FOUND", f"Счет {account_id} не найден")
            alpha = CURRENCY_ALPHA.get(str(row["currency_code"]), "BYN")
            bal = Decimal(row["balance"])
            avail = Decimal(self.store._account_available(db, account_id))
            res = max(Decimal("0.00"), bal - avail)
            return {
                "command_id": command_id,
                "operation": "Balance",
                "status": "OK",
                "account_id": row["account_number"],
                "currency": alpha,
                "balance": format_money(bal),
                "available": format_money(avail),
                "reserved": format_money(res),
                "as_of": self.store.today(),
            }

        accounts = self._client_accounts_summary(db, client_id, currency)
        if not accounts:
            raise BankError(404, "ACCOUNT_NOT_FOUND", "Подходящие счета клиента не найдены")
        return {
            "command_id": command_id,
            "operation": "Balance",
            "status": "OK",
            "accounts": accounts,
            "as_of": self.store.today(),
        }

    def _handle_find_counterparty(
        self, client_id: int, command_id: str, filters: dict[str, Any]
    ) -> dict[str, Any]:
        query = str(filters.get("query") or "").strip()
        if not query:
            raise BankError(400, "QUERY_REQUIRED", "Не задан поисковый запрос контрагента")
        q_cf = query.casefold()
        ids = self.store.client_counterparty_ids.get(client_id, [])
        matches = []
        for cp_id in ids:
            cp = self.store.counterparties.get(cp_id)
            if cp is None:
                continue
            if q_cf in cp["name"].casefold() or q_cf in str(cp.get("unp", "")).casefold():
                matches.append(
                    {
                        "id": cp["counterparty_id"],
                        "name": cp["name"],
                        "unp": cp["unp"],
                        "iban": cp["account"],
                        "bic": cp["bic"],
                        "bank": cp["bank"],
                        "is_known": True,
                    }
                )
        return {
            "command_id": command_id,
            "operation": "FindCounterparty",
            "status": "OK" if matches else "EMPTY",
            "candidates": matches,
        }

    def _match_counterparty_id(self, client_id: int, name: str | None) -> str | None:
        if not name:
            return None
        target = name.casefold()
        for cp_id in self.store.client_counterparty_ids.get(client_id, []):
            cp = self.store.counterparties.get(cp_id)
            if cp and cp["name"].casefold() == target:
                return cp["counterparty_id"]
        return None

    def _handle_transactions(
        self,
        db: sqlite3.Connection,
        client_id: int,
        command_id: str,
        filters: dict[str, Any],
    ) -> dict[str, Any]:
        today_iso = self.store.today()
        payment_id = filters.get("payment_id")
        if payment_id:
            doc_row = self._find_document_by_payment_or_id(db, client_id, str(payment_id))
            if doc_row is None:
                raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ {payment_id} не найден")
            attrs = json.loads(doc_row["attributes"])
            ccy = CURRENCY_ALPHA.get(str(attrs.get("COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE") or "933"), "BYN")
            cp_name = attrs.get("COMMON_COLUMNS_CONTRAGENT")
            cp_id = self._match_counterparty_id(client_id, cp_name)
            doc_status = json.loads(doc_row["status"])
            doc_payload = {
                "document_id": str(doc_row["id"]),
                "account_id": attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT") or "",
                "counterparty_id": cp_id or "",
                "counterparty_name": cp_name or "",
                "amount": format_money(attrs.get("COMMON_COLUMNS_AMOUNT") or "0.00"),
                "currency": ccy,
                "date": _iso_date(attrs.get("COMMON_COLUMNS_DOC_DATE"), today_iso),
                "purpose": attrs.get("PAYMENT_PURPOSE") or "",
                "status": doc_status["name"],
            }
            return {
                "command_id": command_id,
                "operation": "Transactions",
                "status": "OK",
                "document": doc_payload,
                "transactions": [],
            }

        account_id = filters.get("account_id")
        if account_id:
            acct = db.execute(
                "SELECT client_id FROM accounts WHERE account_number = ?", (account_id,)
            ).fetchone()
            if acct is None or int(acct["client_id"]) != client_id:
                raise BankError(404, "ACCOUNT_NOT_FOUND", f"Счет {account_id} не найден")
            rows = db.execute(
                "SELECT * FROM transactions WHERE client_id = ? AND account_number = ? ORDER BY transaction_date DESC, id",
                (client_id, account_id),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM transactions WHERE client_id = ? ORDER BY transaction_date DESC, id",
                (client_id,),
            ).fetchall()

        cp_filter = filters.get("counterparty_id")
        cp_name_filter: str | None = None
        if cp_filter:
            cp = self.store.counterparties.get(str(cp_filter))
            cp_name_filter = cp["name"] if cp else str(cp_filter)

        direction_raw = filters.get("direction")
        direction_filter = None
        if direction_raw == "debit":
            direction_filter = "OUT"
        elif direction_raw == "credit":
            direction_filter = "IN"

        date_from = date.fromisoformat(filters["date_from"]) if filters.get("date_from") else None
        date_to = date.fromisoformat(filters["date_to"]) if filters.get("date_to") else None
        min_amt = Decimal(filters["min_amount"]) if filters.get("min_amount") else None
        max_amt = Decimal(filters["max_amount"]) if filters.get("max_amount") else None
        query = str(filters.get("query") or "").strip().casefold()
        ccy_filter = str(filters.get("currency") or "").upper()
        limit = int(filters.get("limit") or 50)

        items: list[dict[str, Any]] = []
        for row in rows:
            tx_iso = _iso_date(row["transaction_date"], today_iso)
            tx_date = date.fromisoformat(tx_iso)
            amt = Decimal(row["amount"])
            alpha = CURRENCY_ALPHA.get(str(row["currency_code"]), "BYN")
            if date_from and tx_date < date_from:
                continue
            if date_to and tx_date > date_to:
                continue
            if direction_filter and str(row["direction"]).upper() != direction_filter:
                continue
            if ccy_filter and alpha != ccy_filter:
                continue
            if cp_name_filter and cp_name_filter.casefold() not in str(row["counterparty"] or "").casefold():
                continue
            if min_amt is not None and amt < min_amt:
                continue
            if max_amt is not None and amt > max_amt:
                continue
            if query and query not in f"{row['counterparty'] or ''} {row['purpose'] or ''}".casefold():
                continue
            matched_cp_id = self._match_counterparty_id(client_id, row["counterparty"])
            tx_obj: dict[str, Any] = {
                "transaction_id": row["id"],
                "document_id": str(row["document_id"]),
                "account_id": row["account_number"],
                "counterparty_name": row["counterparty"] or "",
                "date": tx_iso,
                "amount": format_money(amt),
                "currency": alpha,
                "direction": "credit" if str(row["direction"]).upper() == "IN" else "debit",
                "purpose": row["purpose"] or "",
            }
            if matched_cp_id:
                tx_obj["counterparty_id"] = matched_cp_id
            items.append(tx_obj)
            if len(items) >= limit:
                break

        return {
            "command_id": command_id,
            "operation": "Transactions",
            "status": "OK" if items else "EMPTY",
            "transactions": items,
        }

    def _handle_forecast(
        self,
        db: sqlite3.Connection,
        client_id: int,
        command_id: str,
        filters: dict[str, Any],
    ) -> dict[str, Any]:
        currency = str(filters.get("currency") or "BYN").upper()
        today_iso = self.store.today()
        today_date = date.fromisoformat(today_iso)

        if filters.get("target_date"):
            target_date = date.fromisoformat(str(filters["target_date"]))
            horizon_days = max(0, (target_date - today_date).days)
        else:
            horizon_days = int(filters.get("horizon_days") or 7)
            target_date = today_date + timedelta(days=horizon_days)

        account_id = filters.get("account_id")
        if account_id:
            row = db.execute(
                "SELECT account_number, client_id, currency_code FROM accounts WHERE account_number = ?",
                (account_id,),
            ).fetchone()
            if row is None or int(row["client_id"]) != client_id:
                raise BankError(404, "ACCOUNT_NOT_FOUND", f"Счет {account_id} не найден")
            alpha = CURRENCY_ALPHA.get(str(row["currency_code"]), "BYN")
            if alpha != currency:
                raise BankError(422, "CURRENCY_MISMATCH", "Валюта счета не совпадает с валютой прогноза")
            starting = Decimal(self.store._account_available(db, account_id))
            target_acct_id = account_id
        else:
            accounts = self._client_accounts_summary(db, client_id, currency)
            if not accounts:
                raise BankError(404, "ACCOUNT_NOT_FOUND", f"Счета в валюте {currency} не найдены")
            starting = sum((Decimal(a["available"]) for a in accounts), Decimal("0.00"))
            target_acct_id = accounts[0]["account_id"]

        outflows = Decimal("0.00")
        components: list[dict[str, str]] = [
            {
                "label": f"Доступный остаток на {today_iso}",
                "amount": format_money(starting),
                "currency": currency,
                "kind": "confirmed",
            }
        ]
        for obl in self.store.obligations.get(client_id, []):
            if str(obl.get("currency", "BYN")).upper() != currency:
                continue
            if account_id and obl.get("accountNumber") != account_id:
                continue
            due = _iso_date(obl.get("dueDate"), target_date.isoformat())
            if due <= target_date.isoformat():
                amt = Decimal(str(obl["amount"])).quantize(Decimal("0.01"))
                outflows += amt
                components.append(
                    {
                        "label": f"{obl.get('name', 'Обязательство')} (срок {due})",
                        "amount": format_money(amt),
                        "currency": currency,
                        "kind": "confirmed",
                    }
                )

        inflows = Decimal("0.00")
        projected = starting + inflows - outflows
        data_gaps = ["Подтверждённые будущие поступления не запланированы в банке"]

        result: dict[str, Any] = {
            "command_id": command_id,
            "operation": "Forecast",
            "status": "OK",
            "account_id": target_acct_id,
            "currency": currency,
            "balance_as_of": today_iso,
            "target_date": target_date.isoformat(),
            "horizon_days": horizon_days,
            "starting_balance": format_money(starting),
            "expected_inflows": format_money(inflows),
            "expected_outflows": format_money(outflows),
            "projected_balance": format_money(projected),
            "components": components,
            "data_gaps": data_gaps,
        }

        if filters.get("payment_amount"):
            planned = Decimal(str(filters["payment_amount"])).quantize(Decimal("0.01"))
            result["planned_purchase_amount"] = format_money(planned)
            if projected < planned:
                result["shortfall_amount"] = format_money(planned - projected)
                result["forecast_status"] = "SHORTFALL_FOR_PLANNED_PAYMENT"
            else:
                result["shortfall_amount"] = "0.00"
                result["forecast_status"] = "SUFFICIENT"

        return result

    def _resolve_counterparty(self, client_id: int, ref: str) -> dict[str, Any]:
        allowed_ids = self.store.client_counterparty_ids.get(client_id, [])
        if ref in allowed_ids and ref in self.store.counterparties:
            return self.store.counterparties[ref]
        ref_cf = ref.casefold().strip()
        for cp_id in allowed_ids:
            cp = self.store.counterparties.get(cp_id)
            if cp and cp["name"].casefold() == ref_cf:
                return cp
        raise BankError(404, "COUNTERPARTY_NOT_FOUND", f"Контрагент {ref} не найден")

    def _handle_create_draft(
        self,
        db: sqlite3.Connection,
        client_id: int,
        command_id: str,
        run_id: str,
        trace_id: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        account_id = str(arguments.get("account_id") or "")
        cp_ref = str(arguments.get("counterparty_id") or "")
        amount_raw = str(arguments.get("amount") or "")
        currency = str(arguments.get("currency") or "BYN").upper()
        purpose = str(arguments.get("purpose") or "").strip()
        exec_date_iso = _iso_date(arguments.get("execution_date"), self.store.today())

        account = db.execute(
            "SELECT account_number, client_id, currency_code, balance FROM accounts WHERE account_number = ?",
            (account_id,),
        ).fetchone()
        if account is None or int(account["client_id"]) != client_id:
            raise BankError(422, "ACCOUNT_NOT_FOUND", "Счет списания не найден у клиента")

        acct_alpha = CURRENCY_ALPHA.get(str(account["currency_code"]), "BYN")
        if acct_alpha != currency:
            raise BankError(422, "CURRENCY_MISMATCH", "Валюта платежа не совпадает с валютой счета")

        try:
            amount = Decimal(amount_raw).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError) as exc:
            raise BankError(422, "INVALID_AMOUNT", "Некорректная сумма платежа") from exc
        if amount <= 0:
            raise BankError(422, "INVALID_AMOUNT", "Сумма должна быть положительной")

        cp = self._resolve_counterparty(client_id, cp_ref)
        available = Decimal(self.store._account_available(db, account_id))
        if available < amount:
            return {
                "command_id": command_id,
                "operation": "CreateDraft",
                "status": "REJECTED",
                "account_id": account_id,
                "counterparty_id": cp["counterparty_id"],
                "requested_amount": format_money(amount),
                "available_amount": format_money(available),
                "deficit_amount": format_money(amount - available),
                "currency": currency,
                "rejection_reasons": [
                    {
                        "rule_id": "POL-003",
                        "rule_version": "v1",
                        "severity": "block",
                        "reason": "Недостаточно доступных средств на счёте",
                    }
                ],
            }

        if not purpose or len(purpose) > 210:
            raise BankError(422, "INVALID_PURPOSE", "Назначение платежа должно быть от 1 до 210 символов")

        client = self.store.clients[client_id]
        creator_id = int(os.getenv("BANK_KAFKA_CREATOR_ID", "30700047"))
        attrs = {
            "PAYMENT_TYPE": "1",
            "PAYMENT_URGENCY": "21",
            "CHARGES_TYPE": "1",
            "COMMON_COLUMNS_DOC_DATE": _doc_date_str(exec_date_iso),
            "COMMON_COLUMNS_DOC_NUMBER": f"DRAFT-{uuid4().hex[:8].upper()}",
            "COMMON_COLUMNS_CUSTOMER_UNP": client["unp"],
            "COMMON_COLUMNS_CUSTOMER_ACCOUNT": account_id,
            "COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE": str(account["currency_code"]),
            "COMMON_COLUMNS_AMOUNT": format_money(amount),
            "PAYMENT_PURPOSE": purpose,
            "COMMON_COLUMNS_CONTRAGENT": cp["name"],
            "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER": cp["unp"],
            "COMMON_COLUMNS_CONTRAGENT_ACCOUNT": cp["account"],
            "CONTRAGENT_BANK_NAME": cp["bank"],
            "COMMON_COLUMNS_CONTRAGENT_BANK_BIC": cp["bic"],
            "COMMON_COLUMNS_CONTRAGENT_BANK_COUNTRY_CODE": "112",
        }
        self.store._validate_document_attributes(client_id, attrs)
        cursor = db.execute(
            """INSERT INTO documents
            (client_id,doc_type,attributes,status,customer_creator_id,
             post_client_creator_id,service_type,
             is_favorite,signatures,required_signatures,version,created_at)
            VALUES(?,?,?,?,?,?,?,0,'[]',1,1,?)""",
            (
                client_id,
                "PAYDOCBY",
                _json(attrs),
                _json(STATUS_READY),
                creator_id,
                None,
                "INTERNET_CLIENT",
                datetime.now(UTC).isoformat(),
            ),
        )
        doc_id = int(cursor.lastrowid)
        doc_row = db.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        mx_row = self.store.mx.ensure_draft(
            db, doc_row, client, cp, self.store.today(), run_id=run_id, trace_id=trace_id
        )
        self.store._audit(
            db,
            command_id,
            "agent",
            "document.draft.created",
            client_id,
            doc_id,
            {"source": "kafka", "runId": run_id, "paymentId": mx_row["payment_id"]},
        )
        return {
            "command_id": command_id,
            "operation": "CreateDraft",
            "status": Status.DRAFT.value,
            "payment_id": mx_row["payment_id"],
            "document_id": str(doc_id),
            "draft_version": int(doc_row["version"]),
            "account_id": account_id,
            "counterparty_id": cp["counterparty_id"],
            "recipient": cp["name"],
            "amount": format_money(amount),
            "currency": currency,
            "purpose": purpose,
            "execution_date": exec_date_iso,
        }

    def _find_document_by_payment_or_id(
        self, db: sqlite3.Connection, client_id: int, payment_ref: str
    ) -> sqlite3.Row | None:
        mx = db.execute(
            "SELECT document_id FROM mx_payments WHERE client_id = ? AND payment_id = ?",
            (client_id, payment_ref),
        ).fetchone()
        if mx is not None:
            return db.execute(
                "SELECT * FROM documents WHERE id = ? AND client_id = ?",
                (int(mx["document_id"]), client_id),
            ).fetchone()
        if payment_ref.isdigit():
            return db.execute(
                "SELECT * FROM documents WHERE id = ? AND client_id = ?",
                (int(payment_ref), client_id),
            ).fetchone()
        return None

    def _handle_edit_draft(
        self,
        db: sqlite3.Connection,
        client_id: int,
        command_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        payment_ref = str(payload.get("payment_id") or "")
        expected_version = int(payload.get("draft_version") or 0)
        changes = payload.get("changes") or {}
        doc_row = self._find_document_by_payment_or_id(db, client_id, payment_ref)
        if doc_row is None:
            raise BankError(404, "DOCUMENT_NOT_FOUND", f"Черновик {payment_ref} не найден")
        if int(doc_row["version"]) != expected_version:
            raise BankError(409, "DOCUMENT_VERSION_CONFLICT", "Версия черновика изменилась")
        status_val = json.loads(doc_row["status"])
        if status_val["id"] not in (STATUS_DRAFT["id"], STATUS_READY["id"]):
            raise BankError(409, "DOCUMENT_LOCKED", "Документ уже подписан и недоступен для правок")

        attrs = json.loads(doc_row["attributes"])
        if changes.get("account_id"):
            attrs["COMMON_COLUMNS_CUSTOMER_ACCOUNT"] = changes["account_id"]
        if changes.get("currency"):
            code = ALPHA_TO_NUMERIC_CCY.get(str(changes["currency"]).upper())
            if not code:
                raise BankError(422, "INVALID_CURRENCY", "Неизвестный код валюты")
            attrs["COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE"] = code
        if changes.get("counterparty_id"):
            cp = self._resolve_counterparty(client_id, str(changes["counterparty_id"]))
            attrs["COMMON_COLUMNS_CONTRAGENT"] = cp["name"]
            attrs["COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER"] = cp["unp"]
            attrs["COMMON_COLUMNS_CONTRAGENT_ACCOUNT"] = cp["account"]
            attrs["CONTRAGENT_BANK_NAME"] = cp["bank"]
            attrs["COMMON_COLUMNS_CONTRAGENT_BANK_BIC"] = cp["bic"]
        if changes.get("amount"):
            attrs["COMMON_COLUMNS_AMOUNT"] = changes["amount"]
        if changes.get("purpose"):
            attrs["PAYMENT_PURPOSE"] = changes["purpose"]
        if changes.get("execution_date"):
            attrs["COMMON_COLUMNS_DOC_DATE"] = _doc_date_str(str(changes["execution_date"]))

        self.store._validate_document_attributes(client_id, attrs)
        doc_id = int(doc_row["id"])
        db.execute(
            "UPDATE documents SET attributes = ?, status = ?, version = version + 1 WHERE id = ?",
            (_json(attrs), _json(STATUS_READY), doc_id),
        )
        updated = db.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        mx_row = self.store.mx.ensure_draft(
            db,
            updated,
            self.store.clients[client_id],
            self.store._counterparty_meta(client_id, attrs),
            self.store.today(),
        )
        return {
            "command_id": command_id,
            "operation": "EditDraft",
            "status": Status.DRAFT.value,
            "payment_id": mx_row["payment_id"],
            "document_id": str(doc_id),
            "draft_version": int(updated["version"]),
        }

    def _handle_cancel_draft(
        self,
        db: sqlite3.Connection,
        client_id: int,
        command_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        payment_ref = str(payload.get("payment_id") or "")
        expected_version = int(payload.get("draft_version") or 0)
        doc_row = self._find_document_by_payment_or_id(db, client_id, payment_ref)
        if doc_row is None:
            raise BankError(404, "DOCUMENT_NOT_FOUND", f"Черновик {payment_ref} не найден")
        if int(doc_row["version"]) != expected_version:
            raise BankError(409, "DOCUMENT_VERSION_CONFLICT", "Версия черновика изменилась")
        status_val = json.loads(doc_row["status"])
        if status_val["id"] not in (STATUS_DRAFT["id"], STATUS_READY["id"]):
            raise BankError(409, "DOCUMENT_LOCKED", "Нельзя отменить документ в текущем статусе")

        doc_id = int(doc_row["id"])
        cancelled = {**STATUS_REJECTED, "businessDescription": "Черновик отменен пользователем"}
        db.execute(
            "UPDATE documents SET status = ?, version = version + 1 WHERE id = ?",
            (_json(cancelled), doc_id),
        )
        db.execute(
            "UPDATE otp_challenges SET consumed_at = ? WHERE client_id = ? AND document_id = ? AND consumed_at IS NULL",
            (datetime.now(UTC).isoformat(), client_id, doc_id),
        )
        updated = db.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        attrs = json.loads(updated["attributes"])
        avail = self.store._account_available(db, attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT"))
        mx_row = self.store.mx.ensure_draft(
            db,
            updated,
            self.store.clients[client_id],
            self.store._counterparty_meta(client_id, attrs),
            self.store.today(),
        )
        self.store.mx._transition(
            db,
            doc_id,
            Status.CANCELLED,
            utc_text(datetime.now(UTC)),
            avail,
            reason="CANCELLED_BY_USER",
            stage="СДБО",
            emit_outbox=False,
        )
        return {
            "command_id": command_id,
            "operation": "CancelDraft",
            "status": Status.CANCELLED.value,
            "payment_id": mx_row["payment_id"],
            "document_id": str(doc_id),
            "draft_version": int(updated["version"]),
        }

    def _handle_payment_status(
        self,
        db: sqlite3.Connection,
        client_id: int,
        command_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        payment_ref = str(payload.get("payment_id") or "")
        doc_row = self._find_document_by_payment_or_id(db, client_id, payment_ref)
        if doc_row is None:
            raise BankError(404, "PAYMENT_NOT_FOUND", f"Платеж {payment_ref} не найден")
        doc_id = int(doc_row["id"])
        attrs = json.loads(doc_row["attributes"])
        avail = self.store._account_available(db, attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT"))
        mx_row = db.execute(
            "SELECT * FROM mx_payments WHERE client_id = ? AND document_id = ?",
            (client_id, doc_id),
        ).fetchone()
        if mx_row is not None:
            summary = self.store.mx.get_summary(db, client_id, doc_id)
            return {
                "command_id": command_id,
                "operation": "PaymentStatus",
                "status": summary["status"],
                "display_status": summary["display_status"],
                "stage": summary["stage"],
                "reason_code": summary["reason_code"],
                "reason": summary["reason"],
                "next_step": summary["next_step"],
                "payment_id": summary["payment_id"],
                "document_id": doc_id,
                "draft_version": summary["draft_version"],
                "state_version": max(1, summary["state_version"]),
                "document_date": summary["document_date"],
                "signed_at": summary["signed_at"],
                "bank_accepted_at": summary["bank_accepted_at"],
                "settled_at": summary["settled_at"],
                "credited_at": summary["credited_at"],
                "returned_at": summary["returned_at"],
                "reconciliation": summary["reconciliation"],
                "amount": summary["amount"],
                "currency": summary["currency"],
                "account_balance_after": avail,
            }

        doc_status = json.loads(doc_row["status"])
        status_map = {
            STATUS_DRAFT["id"]: Status.DRAFT,
            STATUS_READY["id"]: Status.DRAFT,
            STATUS_SECOND_SIGNATURE["id"]: Status.SIGNED,
            STATUS_ACCEPTED["id"]: Status.ACCEPTED,
            STATUS_EXECUTED["id"]: Status.CREDITED,
            STATUS_REJECTED["id"]: Status.REJECTED,
        }
        mapped = status_map.get(int(doc_status["id"]), Status.DRAFT)
        stage, label, next_step = STAGES[mapped]
        ccy = CURRENCY_ALPHA.get(str(attrs.get("COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE") or "933"), "BYN")
        return {
            "command_id": command_id,
            "operation": "PaymentStatus",
            "status": mapped.value,
            "display_status": label,
            "stage": stage,
            "reason_code": None,
            "reason": REASONS.get(doc_status.get("businessDescription")),
            "next_step": next_step,
            "payment_id": payment_ref or str(doc_id),
            "document_id": doc_id,
            "draft_version": int(doc_row["version"]),
            "state_version": 1,
            "document_date": _iso_date(attrs.get("COMMON_COLUMNS_DOC_DATE"), self.store.today()),
            "signed_at": doc_row["signed_at"],
            "bank_accepted_at": None,
            "settled_at": None,
            "credited_at": None,
            "returned_at": None,
            "reconciliation": "PENDING",
            "amount": format_money(attrs.get("COMMON_COLUMNS_AMOUNT") or "0.00"),
            "currency": ccy,
            "account_balance_after": avail,
        }
