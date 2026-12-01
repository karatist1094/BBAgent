from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hmac import compare_digest
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from app.errors import BankError
from app.mx.engine import MxEngine

ROOT = Path(__file__).resolve().parent
DEFAULT_SEED_PATH = ROOT / "data" / "seed.json"
DEFAULT_DB_PATH = ROOT.parent / "data" / "mock_bank.sqlite3"

STATUS_DRAFT = {
    "id": 17000,
    "name": "Черновик",
    "businessDescription": None,
    "iconName": "Warning",
    "statusColor": "#F5A623",
}
STATUS_READY = {
    "id": 17010,
    "name": "Готов к подписанию",
    "businessDescription": None,
    "iconName": "InProgress",
    "statusColor": "#F5A623",
}
STATUS_SECOND_SIGNATURE = {
    "id": 17015,
    "name": "Требуется вторая подпись",
    "businessDescription": None,
    "iconName": "Warning",
    "statusColor": "#F5A623",
}
STATUS_ACCEPTED = {
    "id": 17020,
    "name": "Принят банком",
    "businessDescription": None,
    "iconName": "InProgress",
    "statusColor": "#2B7DE9",
}
STATUS_EXECUTED = {
    "id": 17041,
    "name": "Исполнен",
    "businessDescription": None,
    "iconName": "Success",
    "statusColor": "#21A19A",
}
STATUS_REJECTED = {
    "id": 17042,
    "name": "Отклонен",
    "businessDescription": None,
    "iconName": "Error",
    "statusColor": "#E53E3E",
}

EDITABLE_ATTRIBUTES = {
    "PAYMENT_TYPE",
    "PAYMENT_URGENCY",
    "CHARGES_TYPE",
    "COMMON_COLUMNS_DOC_DATE",
    "COMMON_COLUMNS_DOC_NUMBER",
    "COMMON_COLUMNS_CUSTOMER_ACCOUNT",
    "COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE",
    "COMMON_COLUMNS_AMOUNT",
    "PAYMENT_PURPOSE",
    "COMMON_COLUMNS_CONTRAGENT",
    "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER",
    "COMMON_COLUMNS_CONTRAGENT_ACCOUNT",
    "CONTRAGENT_BANK_NAME",
    "COMMON_COLUMNS_CONTRAGENT_BANK_BIC",
    "COMMON_COLUMNS_CONTRAGENT_BANK_COUNTRY_CODE",
}
READ_ONLY_ATTRIBUTES = {
    "COMMON_COLUMNS_CUSTOMER_UNP",
    "COMMON_COLUMNS_DATE_RECEIVED",
    "COMMON_COLUMNS_DATE_EXECUTION",
    "COMMON_COLUMNS_DOC_REFERENCE",
}
REQUIRED_ATTRIBUTES = {
    "PAYMENT_TYPE": "Вид платежа",
    "PAYMENT_URGENCY": "Очередность платежа",
    "CHARGES_TYPE": "Оплата банковских комиссий",
    "COMMON_COLUMNS_DOC_DATE": "Дата документа",
    "COMMON_COLUMNS_DOC_NUMBER": "Номер документа",
    "COMMON_COLUMNS_CUSTOMER_ACCOUNT": "Счет списания",
    "COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE": "Валюта",
    "COMMON_COLUMNS_AMOUNT": "Сумма",
    "PAYMENT_PURPOSE": "Назначение платежа",
    "COMMON_COLUMNS_CONTRAGENT": "Получатель",
    "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER": "УНП получателя",
    "COMMON_COLUMNS_CONTRAGENT_ACCOUNT": "Счет получателя",
    "CONTRAGENT_BANK_NAME": "Банк получателя",
    "COMMON_COLUMNS_CONTRAGENT_BANK_BIC": "БИК получателя",
    "COMMON_COLUMNS_CONTRAGENT_BANK_COUNTRY_CODE": "Код страны банка получателя",
}
CURRENCY_ALPHA = {"933": "BYN", "840": "USD", "978": "EUR", "643": "RUB"}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _money(value: str | Decimal) -> Decimal:
    raw = str(value)
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?", raw):
        raise BankError(
            422,
            "INVALID_AMOUNT",
            "Сумма должна передаваться десятичной строкой не более чем с двумя знаками после запятой",
        )
    try:
        amount = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise BankError(422, "INVALID_AMOUNT", "Сумма должна быть десятичным числом") from exc
    exponent = amount.as_tuple().exponent
    if not amount.is_finite() or amount <= 0 or not isinstance(exponent, int) or exponent < -2:
        raise BankError(
            422,
            "INVALID_AMOUNT",
            "Сумма должна быть положительной и содержать не более двух знаков после запятой",
        )
    return amount.quantize(Decimal("0.01"))


def format_money(value: Decimal | str) -> str:
    return f"{Decimal(str(value)).quantize(Decimal('0.01')):.2f}"


def _status(value: dict[str, Any] | None) -> dict[str, Any]:
    return dict(value or STATUS_DRAFT)


class BankStore:
    """SQLite-backed deterministic bank simulator; there is no user/session identity."""

    def __init__(
        self,
        database_path: str | Path | None = None,
        seed_path: str | Path | None = None,
        otp_code: str | None = None,
    ) -> None:
        self.database_path = Path(database_path or os.getenv("BANK_DB_PATH", str(DEFAULT_DB_PATH)))
        self.seed_path = Path(seed_path or os.getenv("BANK_SEED_PATH", str(DEFAULT_SEED_PATH)))
        self.otp_code = otp_code or os.getenv("BANK_OTP_CODE", "123456")
        self.otp_ttl_seconds = max(1, int(os.getenv("BANK_OTP_TTL_SECONDS", "300")))
        self._lock = threading.RLock()
        self.mx = MxEngine()
        self._seed = json.loads(self.seed_path.read_text(encoding="utf-8"))
        self.clients = {int(client["id"]): client for client in self._seed["clients"]}
        self.counterparties = {
            item["counterparty_id"]: item for item in self._seed["counterparties"]
        }
        self.client_counterparty_ids = {
            int(key): value for key, value in self._seed["client_counterparties"].items()
        }
        self.obligations = {
            int(key): value for key, value in self._seed.get("obligations", {}).items()
        }
        if str(self.database_path) != ":memory:":
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(
            str(self.database_path), check_same_thread=False, isolation_level=None, timeout=10
        )
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.execute("PRAGMA busy_timeout=10000")
        if str(self.database_path) != ":memory:":
            self.connection.execute("PRAGMA journal_mode=WAL")
        self._create_schema()
        if not self.connection.execute("SELECT value FROM metadata WHERE key='seeded'").fetchone():
            self.reset()

    def close(self) -> None:
        with self._lock:
            self.connection.close()

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS accounts (
                account_number TEXT PRIMARY KEY,
                client_id INTEGER NOT NULL,
                currency_code TEXT NOT NULL,
                balance TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_accounts_client ON accounts(client_id);
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER NOT NULL,
                doc_type TEXT NOT NULL,
                attributes TEXT NOT NULL,
                status TEXT NOT NULL,
                customer_creator_id INTEGER NOT NULL,
                post_client_creator_id INTEGER,
                service_type TEXT NOT NULL,
                is_favorite INTEGER NOT NULL DEFAULT 0,
                signatures TEXT NOT NULL DEFAULT '[]',
                required_signatures INTEGER NOT NULL DEFAULT 1,
                version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                signed_at TEXT,
                UNIQUE(client_id, id)
            );
            CREATE INDEX IF NOT EXISTS ix_documents_client_date ON documents(client_id, id);
            CREATE TABLE IF NOT EXISTS idempotency (
                key TEXT PRIMARY KEY,
                operation TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                response TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS otp_challenges (
                challenge_id TEXT PRIMARY KEY,
                client_id INTEGER NOT NULL,
                document_id INTEGER NOT NULL,
                signer_id INTEGER NOT NULL,
                document_version INTEGER NOT NULL,
                code_hash TEXT NOT NULL,
                issued_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                consumed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS ix_otp_document_signer
                ON otp_challenges(client_id,document_id,signer_id,issued_at);
            CREATE TABLE IF NOT EXISTS faults (
                operation TEXT PRIMARY KEY,
                status_code INTEGER NOT NULL,
                remaining INTEGER NOT NULL,
                message TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                client_id INTEGER,
                document_id INTEGER,
                timestamp TEXT NOT NULL,
                details TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS transactions (
                id TEXT PRIMARY KEY,
                document_id INTEGER NOT NULL UNIQUE,
                client_id INTEGER NOT NULL,
                account_number TEXT NOT NULL,
                direction TEXT NOT NULL,
                amount TEXT NOT NULL,
                currency_code TEXT NOT NULL,
                counterparty TEXT,
                purpose TEXT,
                transaction_date TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_transactions_account_date
                ON transactions(account_number, transaction_date);
            """
        )
        self.mx.create_schema(self.connection)

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self.connection.execute("BEGIN IMMEDIATE")
            try:
                yield self.connection
                self.connection.execute("COMMIT")
            except Exception:
                self.connection.execute("ROLLBACK")
                raise

    def _now(self) -> datetime:
        row = self.connection.execute("SELECT value FROM metadata WHERE key='today'").fetchone()
        current_date = (
            date.fromisoformat(row["value"]) if row else date.fromisoformat(self._seed["as_of"])
        )
        return datetime.combine(current_date, datetime.now(UTC).time(), tzinfo=UTC)

    def today(self) -> str:
        with self._lock:
            row = self.connection.execute("SELECT value FROM metadata WHERE key='today'").fetchone()
            return row["value"] if row else self._seed["as_of"]

    def set_today(self, value: date) -> dict[str, str]:
        with self._transaction() as db:
            db.execute(
                "INSERT INTO metadata(key,value) VALUES('today',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (value.isoformat(),),
            )
        return {"today": value.isoformat()}

    def reset(self, scenario: str = "archive") -> dict[str, Any]:
        with self._transaction() as db:
            self.mx.clear_state(db)
            for table in (
                "transactions",
                "audit_events",
                "otp_challenges",
                "idempotency",
                "faults",
                "documents",
                "accounts",
            ):
                db.execute(f"DELETE FROM {table}")
            db.execute("DELETE FROM metadata")
            for account in self._seed["accounts"]:
                db.execute(
                    "INSERT INTO accounts(account_number,client_id,currency_code,balance) VALUES(?,?,?,?)",
                    (
                        account["account_number"],
                        int(account["client_id"]),
                        str(account.get("currency_code", "933")),
                        format_money(account.get("balance", "0")),
                    ),
                )
            for item in self._seed["documents"]:
                doc = item["document"]
                attrs = {
                    entry["enumName"]: entry.get("value") for entry in doc.get("attributes", [])
                }
                direction = str(attrs.get("COMMON_COLUMNS_DIRECTION", "OUT")).upper()
                db.execute(
                    """INSERT INTO documents
                    (id,client_id,doc_type,attributes,status,customer_creator_id,
                     post_client_creator_id,service_type,is_favorite,signatures,
                     required_signatures,version,created_at,signed_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        int(doc["id"]),
                        int(item["client_id"]),
                        str(doc.get("docType", "PAYDOCBY")),
                        _json(attrs),
                        _json(doc.get("status", STATUS_EXECUTED)),
                        int(doc.get("customerCreatorId", 30700047)),
                        doc.get("postClientCreatorId"),
                        str(doc.get("serviceType", "MOBILE_CLIENT")),
                        int(bool(doc.get("isFavorite", False))),
                        "[]",
                        1,
                        1,
                        str(attrs.get("COMMON_COLUMNS_DOC_DATE", self._seed["as_of"])),
                        attrs.get("COMMON_COLUMNS_DATE_RECEIVED"),
                    ),
                )
                if int(doc.get("status", {}).get("id", 0)) == STATUS_EXECUTED["id"]:
                    amount = attrs.get("COMMON_COLUMNS_AMOUNT")
                    account = attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT")
                    if amount and account:
                        db.execute(
                            """INSERT OR IGNORE INTO transactions
                            (id,document_id,client_id,account_number,direction,amount,
                             currency_code,counterparty,purpose,transaction_date)
                            VALUES(?,?,?,?,?,?,?,?,?,?)""",
                            (
                                str(uuid4()),
                                int(doc["id"]),
                                int(item["client_id"]),
                                account,
                                direction,
                                format_money(amount),
                                str(attrs.get("COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE", "933")),
                                attrs.get("COMMON_COLUMNS_CONTRAGENT"),
                                attrs.get("PAYMENT_PURPOSE"),
                                str(
                                    attrs.get("COMMON_COLUMNS_DATE_EXECUTION")
                                    or attrs.get("COMMON_COLUMNS_DOC_DATE")
                                    or self._seed["as_of"]
                                ),
                            ),
                        )
            db.execute("INSERT INTO metadata(key,value) VALUES('today',?)", (self._seed["as_of"],))
            db.execute("INSERT INTO metadata(key,value) VALUES('seeded','1')")
        if scenario != "archive":
            self.apply_scenario(scenario)
        return {
            "scenario": scenario,
            "today": self.today(),
            "accounts": len(self._seed["accounts"]),
            "documents": len(self._seed["documents"]),
        }

    def apply_scenario(self, scenario: str) -> dict[str, Any]:
        amounts = {"S4": "3000.00", "S5_2000": "2000.00", "S5_1999": "1999.00", "S7_800": "800.00"}
        if scenario not in amounts:
            raise BankError(400, "INVALID_SCENARIO", f"Неизвестный сценарий: {scenario}")
        account_number = next(
            account["account_number"]
            for account in self._seed["accounts"]
            if int(account["client_id"]) == 2000000020
        )
        with self._transaction() as db:
            db.execute(
                "UPDATE accounts SET balance=? WHERE account_number=?",
                (amounts[scenario], account_number),
            )
            db.execute("DELETE FROM transactions WHERE account_number=?", (account_number,))
            db.execute(
                "INSERT INTO metadata(key,value) VALUES('scenario',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (scenario,),
            )
        return {"scenario": scenario, "accountNumber": account_number, "balance": amounts[scenario]}

    def inject_fault(
        self, operation: str, status_code: int, count: int, message: str
    ) -> dict[str, Any]:
        with self._transaction() as db:
            db.execute(
                """INSERT INTO faults(operation,status_code,remaining,message) VALUES(?,?,?,?)
                ON CONFLICT(operation) DO UPDATE SET status_code=excluded.status_code,
                remaining=excluded.remaining,message=excluded.message""",
                (operation, status_code, count, message),
            )
        return {"operation": operation, "statusCode": status_code, "count": count}

    def clear_faults(self) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM faults")

    def consume_fault(self, operation: str) -> None:
        with self._transaction() as db:
            row = db.execute(
                "SELECT status_code,remaining,message FROM faults WHERE operation IN (?, '*') "
                "ORDER BY CASE WHEN operation=? THEN 0 ELSE 1 END LIMIT 1",
                (operation, operation),
            ).fetchone()
            if row is None:
                return
            key_row = db.execute(
                "SELECT operation FROM faults WHERE operation IN (?, '*') "
                "ORDER BY CASE WHEN operation=? THEN 0 ELSE 1 END LIMIT 1",
                (operation, operation),
            ).fetchone()
            db.execute(
                "UPDATE faults SET remaining=remaining-1 WHERE operation=?",
                (key_row["operation"],),
            )
            db.execute(
                "DELETE FROM faults WHERE operation=? AND remaining<=0", (key_row["operation"],)
            )
        raise BankError(int(row["status_code"]), "MOCK_FAULT", str(row["message"]))

    def client(self, client_id: int) -> dict[str, Any]:
        client = self.clients.get(client_id)
        if client is None:
            raise BankError(404, "CLIENT_NOT_FOUND", f"Клиент с id={client_id} не найден")
        return json.loads(_json(client))

    def client_counterparties(
        self, client_id: int, *, name: str | None = None, unp: str | None = None
    ) -> list[dict[str, Any]]:
        self.client(client_id)
        ids = self.client_counterparty_ids.get(client_id, [])
        result = [self.counterparties[item] for item in ids if item in self.counterparties]
        if name:
            query = name.casefold().strip()
            result = [cp for cp in result if query in cp["name"].casefold()]
        if unp:
            result = [cp for cp in result if cp["unp"] == unp]
        return json.loads(_json(result))

    def account(self, account_number: str) -> sqlite3.Row:
        with self._lock:
            row = self.connection.execute(
                "SELECT account_number,client_id,currency_code,balance FROM accounts WHERE account_number=?",
                (account_number,),
            ).fetchone()
        if row is None:
            self._validate_iban(account_number)
            raise BankError(404, "ACCOUNT_NOT_FOUND", f"Счет {account_number} не найден")
        return row

    def _validate_iban(self, iban: str) -> None:
        if not re.fullmatch(r"BY[A-Z0-9]{26}", iban):
            raise BankError(400, "INVALID_IBAN", "Некорректный формат IBAN")
        with self._lock:
            known = {
                row["account_number"]
                for row in self.connection.execute("SELECT account_number FROM accounts")
            }
        known.update(cp["account"] for cp in self.counterparties.values())
        # Organizer-provided fixtures are intentionally synthetic and fail Mod-97.
        if iban in known:
            return
        rearranged = iban[4:] + iban[:4]
        digits = "".join(str(ord(char) - 55) if char.isalpha() else char for char in rearranged)
        remainder = 0
        for char in digits:
            remainder = (remainder * 10 + int(char)) % 97
        if remainder != 1:
            raise BankError(400, "INVALID_IBAN_CHECKSUM", "Неверная контрольная сумма IBAN")

    def balance(self, account_number: str) -> dict[str, Any]:
        with self._lock:
            row = self.account(account_number)
            balance = Decimal(row["balance"])
            reserved = self.connection.execute(
                "SELECT attributes FROM documents WHERE status IN (?,?)",
                (_json(STATUS_ACCEPTED), _json(STATUS_SECOND_SIGNATURE)),
            ).fetchall()
            reserved_total = Decimal("0.00")
            for document in reserved:
                attrs = json.loads(document["attributes"])
                if attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT") == account_number:
                    reserved_total += Decimal(str(attrs.get("COMMON_COLUMNS_AMOUNT") or "0"))
            available = max(Decimal("0.00"), balance - reserved_total)
            code = str(row["currency_code"])
            return {
                "accountNumber": row["account_number"],
                "clientId": int(row["client_id"]),
                "currency": {"code": code, "alphaCode": CURRENCY_ALPHA.get(code, code)},
                "balance": format_money(balance),
                "available": format_money(available),
                "reserved": format_money(reserved_total),
            }

    def list_documents(
        self,
        client_id: int,
        *,
        doc_type: str | None = None,
        status_id: int | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        is_favorite: bool | None = None,
        account_number: str | None = None,
        counterparty: str | None = None,
        direction: str | None = None,
        min_amount: Decimal | None = None,
        max_amount: Decimal | None = None,
        text: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        self.client(client_id)
        if account_number:
            account = self.account(account_number)
            if int(account["client_id"]) != client_id:
                raise BankError(404, "ACCOUNT_NOT_FOUND", "Счет клиента не найден")
        with self._lock:
            rows = self.connection.execute(
                "SELECT * FROM documents WHERE client_id=? ORDER BY id DESC", (client_id,)
            ).fetchall()
        result = []
        for row in rows:
            doc = self._document_dict(row)
            attrs = {item["enumName"]: item.get("value") for item in doc["attributes"]}
            doc_date = self._parse_doc_date(attrs.get("COMMON_COLUMNS_DOC_DATE"))
            amount = Decimal(str(attrs.get("COMMON_COLUMNS_AMOUNT") or "0"))
            if doc_type and doc["docType"] != doc_type:
                continue
            if status_id is not None and doc["status"]["id"] != status_id:
                continue
            if date_from and (doc_date is None or doc_date < date_from):
                continue
            if date_to and (doc_date is None or doc_date > date_to):
                continue
            if is_favorite is not None and doc["isFavorite"] != is_favorite:
                continue
            if account_number and attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT") != account_number:
                continue
            if (
                counterparty
                and counterparty.casefold()
                not in str(attrs.get("COMMON_COLUMNS_CONTRAGENT", "")).casefold()
            ):
                continue
            actual_direction = str(attrs.get("COMMON_COLUMNS_DIRECTION", "OUT")).upper()
            if direction and actual_direction != direction.upper():
                continue
            if min_amount is not None and amount < min_amount:
                continue
            if max_amount is not None and amount > max_amount:
                continue
            if text:
                haystack = " ".join(
                    str(attrs.get(key) or "")
                    for key in ("PAYMENT_PURPOSE", "COMMON_COLUMNS_CONTRAGENT")
                )
                if text.casefold() not in haystack.casefold():
                    continue
            result.append(doc)
        return result[offset : offset + limit]

    def get_document(self, client_id: int, document_id: int) -> dict[str, Any]:
        self.client(client_id)
        with self._lock:
            row = self.connection.execute(
                "SELECT * FROM documents WHERE id=? AND client_id=?",
                (document_id, client_id),
            ).fetchone()
        if row is None:
            raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ id={document_id} не найден")
        return self._document_dict(row)

    def create_document(
        self,
        client_id: int,
        body: dict[str, Any],
        idempotency_key: str,
        request_id: str,
        post_client_creator_id: int | None = None,
        actor_user_id: str | None = None,
    ) -> tuple[int, dict[str, Any], bool]:
        self.client(client_id)
        self._validate_idempotency_key(idempotency_key)
        request_hash = hashlib.sha256(
            _json({"client_id": client_id, "body": body}).encode()
        ).hexdigest()
        with self._transaction() as db:
            cached = self._idempotent_result(db, idempotency_key, "documents.create", request_hash)
            if cached:
                return cached[0], cached[1], True
            client = self.clients[client_id]
            first_account = client.get("accounts", [None])[0] if client.get("accounts") else None
            account_row = (
                db.execute(
                    "SELECT currency_code FROM accounts WHERE account_number=? AND client_id=?",
                    (first_account, client_id),
                ).fetchone()
                if first_account
                else None
            )
            doc_date = self.today()
            attrs: dict[str, Any] = {
                "PAYMENT_TYPE": "1",
                "PAYMENT_URGENCY": "21",
                "CHARGES_TYPE": "1",
                "COMMON_COLUMNS_DOC_DATE": datetime.strptime(doc_date, "%Y-%m-%d").strftime(
                    "%d.%m.%Y"
                ),
                "COMMON_COLUMNS_DOC_NUMBER": f"DRAFT-{uuid4().hex[:8].upper()}",
                "COMMON_COLUMNS_CUSTOMER_UNP": client["unp"],
                "COMMON_COLUMNS_CUSTOMER_ACCOUNT": first_account,
                "COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE": account_row["currency_code"]
                if account_row
                else "933",
            }
            cursor = db.execute(
                """INSERT INTO documents
                (client_id,doc_type,attributes,status,customer_creator_id,
                 post_client_creator_id,service_type,
                 is_favorite,signatures,required_signatures,version,created_at)
                VALUES(?,?,?,?,?,?,?,0,'[]',1,1,?)""",
                (
                    client_id,
                    body["docType"],
                    _json(attrs),
                    _json(STATUS_DRAFT),
                    body["customerCreatorId"],
                    post_client_creator_id,
                    body["serviceType"],
                    datetime.now(UTC).isoformat(),
                ),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("SQLite did not return the created document id")
            document_id = int(cursor.lastrowid)
            response = {"id": document_id}
            self._save_idempotency(
                db, idempotency_key, "documents.create", request_hash, 201, response
            )
            self._audit(
                db,
                request_id,
                "agent",
                "document.draft.created",
                client_id,
                document_id,
                {"initiator": body, "profileUserId": actor_user_id},
            )
        return 201, response, False

    def patch_document(
        self,
        client_id: int,
        document_id: int,
        body: dict[str, Any],
        request_id: str,
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        self.client(client_id)
        items = body["attributes"]
        keys = [item["enumName"] for item in items]
        if len(set(keys)) != len(keys):
            raise BankError(400, "DUPLICATE_ATTRIBUTE", "В запросе повторяются одинаковые enumName")
        unknown = set(keys) - EDITABLE_ATTRIBUTES
        readonly = set(keys) & READ_ONLY_ATTRIBUTES
        if readonly:
            raise BankError(
                400,
                "READ_ONLY_ATTRIBUTE",
                f"Нельзя изменять системные атрибуты: {', '.join(sorted(readonly))}",
            )
        if unknown:
            raise BankError(
                400, "UNKNOWN_ATTRIBUTE", f"Неизвестные атрибуты: {', '.join(sorted(unknown))}"
            )
        with self._transaction() as db:
            row = db.execute(
                "SELECT * FROM documents WHERE id=? AND client_id=?",
                (document_id, client_id),
            ).fetchone()
            if row is None:
                raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ id={document_id} не найден")
            status_value = json.loads(row["status"])
            if status_value["id"] not in (STATUS_DRAFT["id"], STATUS_READY["id"]):
                raise BankError(
                    409,
                    "DOCUMENT_LOCKED",
                    f"Документ id={document_id} нельзя редактировать в статусе «{status_value['name']}»",
                )
            attrs = json.loads(row["attributes"])
            for item in items:
                value = item["value"]
                if value is None or value == "":
                    attrs[item["enumName"]] = None
                else:
                    attrs[item["enumName"]] = value
            self._validate_document_attributes(client_id, attrs)
            if body.get("isFavorite") is not None:
                is_favorite = int(body["isFavorite"])
            else:
                is_favorite = int(row["is_favorite"])
            missing = [label for key, label in REQUIRED_ATTRIBUTES.items() if not attrs.get(key)]
            current_status = STATUS_DRAFT if missing else STATUS_READY
            if missing:
                current_status = {
                    **STATUS_DRAFT,
                    "businessDescription": "Не заполнены обязательные поля: " + ", ".join(missing),
                }
            db.execute(
                """UPDATE documents SET attributes=?,status=?,is_favorite=?,
                version=version+1 WHERE id=? AND client_id=?""",
                (_json(attrs), _json(current_status), is_favorite, document_id, client_id),
            )
            self._audit(
                db,
                request_id,
                "agent",
                "document.draft.updated",
                client_id,
                document_id,
                {
                    "attributeNames": keys,
                    "isFavorite": bool(is_favorite),
                    "version": int(row["version"]) + 1,
                    "profileUserId": actor_user_id,
                },
            )
            updated = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            if (
                db.execute("SELECT 1 FROM mx_payments WHERE document_id=?", (document_id,)).fetchone()
                is not None
            ):
                self.mx.ensure_draft(
                    db,
                    updated,
                    self.clients[client_id],
                    self._counterparty_meta(client_id, attrs),
                    self.today(),
                )
            return self._document_dict(updated)

    def issue_otp(
        self,
        client_id: int,
        document_id: int,
        signer_id: int,
        request_id: str,
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        self.client(client_id)
        with self._transaction() as db:
            row = db.execute(
                "SELECT * FROM documents WHERE id=? AND client_id=?",
                (document_id, client_id),
            ).fetchone()
            if row is None:
                raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ id={document_id} не найден")
            current_status = json.loads(row["status"])
            if current_status["id"] not in (STATUS_READY["id"], STATUS_SECOND_SIGNATURE["id"]):
                raise BankError(
                    409,
                    "DOCUMENT_NOT_READY",
                    "OTP можно запросить только для готового к подписи документа",
                )
            existing_signatures = json.loads(row["signatures"])
            if any(int(item["signerId"]) == signer_id for item in existing_signatures):
                raise BankError(
                    409, "ALREADY_SIGNED_BY_USER", "Этот подписант уже подписал документ"
                )

            now = datetime.now(UTC)
            expires_at = now + timedelta(seconds=self.otp_ttl_seconds)
            db.execute(
                """UPDATE otp_challenges SET consumed_at=?
                WHERE client_id=? AND document_id=? AND signer_id=? AND consumed_at IS NULL""",
                (now.isoformat(), client_id, document_id, signer_id),
            )
            challenge_id = str(uuid4())
            db.execute(
                """INSERT INTO otp_challenges
                (challenge_id,client_id,document_id,signer_id,document_version,
                 code_hash,issued_at,expires_at)
                VALUES(?,?,?,?,?,?,?,?)""",
                (
                    challenge_id,
                    client_id,
                    document_id,
                    signer_id,
                    int(row["version"]),
                    hashlib.sha256(self.otp_code.encode()).hexdigest(),
                    now.isoformat(),
                    expires_at.isoformat(),
                ),
            )
            self._audit(
                db,
                request_id,
                "system",
                "signature.otp.issued",
                client_id,
                document_id,
                {
                    "signerId": signer_id,
                    "documentVersion": int(row["version"]),
                    "expiresAt": expires_at.isoformat(),
                    "profileUserId": actor_user_id,
                },
            )
        return {"challengeId": challenge_id, "expiresAt": expires_at.isoformat()}

    def sign_document(
        self,
        client_id: int,
        document_id: int,
        body: dict[str, Any],
        idempotency_key: str,
        request_id: str,
        actor_user_id: str | None = None,
    ) -> tuple[int, dict[str, Any], bool]:
        self.client(client_id)
        self._validate_idempotency_key(idempotency_key)
        self._validate_signature(body)
        request_hash = hashlib.sha256(
            _json({"client_id": client_id, "document_id": document_id, "body": body}).encode()
        ).hexdigest()
        with self._transaction() as db:
            cached = self._idempotent_result(db, idempotency_key, "documents.sign", request_hash)
            if cached:
                return cached[0], cached[1], True
            row = db.execute(
                "SELECT * FROM documents WHERE id=? AND client_id=?",
                (document_id, client_id),
            ).fetchone()
            if row is None:
                raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ id={document_id} не найден")
            current_status = json.loads(row["status"])
            if current_status["id"] not in (STATUS_READY["id"], STATUS_SECOND_SIGNATURE["id"]):
                raise BankError(
                    409,
                    "DOCUMENT_NOT_READY",
                    f"Документ находится в статусе «{current_status['name']}» и не может быть подписан",
                )
            attrs = json.loads(row["attributes"])
            missing = [label for key, label in REQUIRED_ATTRIBUTES.items() if not attrs.get(key)]
            if missing:
                raise BankError(
                    409,
                    "DOCUMENT_INCOMPLETE",
                    "Не заполнены обязательные реквизиты: " + ", ".join(missing),
                )
            amount = _money(attrs["COMMON_COLUMNS_AMOUNT"])
            account_number = attrs["COMMON_COLUMNS_CUSTOMER_ACCOUNT"]
            account = db.execute(
                "SELECT balance,currency_code FROM accounts WHERE account_number=? AND client_id=?",
                (account_number, client_id),
            ).fetchone()
            if account is None:
                raise BankError(
                    422, "ACCOUNT_NOT_FOUND", "Счет списания не принадлежит этому клиенту"
                )
            if str(account["currency_code"]) != str(attrs["COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE"]):
                raise BankError(
                    422, "CURRENCY_MISMATCH", "Валюта документа не совпадает с валютой счета"
                )
            balance = Decimal(account["balance"])
            reserved = Decimal("0.00")
            accepted_rows = db.execute(
                "SELECT attributes FROM documents WHERE status IN (?,?) AND id<>?",
                (_json(STATUS_ACCEPTED), _json(STATUS_SECOND_SIGNATURE), document_id),
            ).fetchall()
            for accepted in accepted_rows:
                accepted_attrs = json.loads(accepted["attributes"])
                if accepted_attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT") == account_number:
                    reserved += Decimal(str(accepted_attrs.get("COMMON_COLUMNS_AMOUNT") or "0"))
            if balance - reserved < amount:
                raise BankError(
                    422,
                    "INSUFFICIENT_FUNDS",
                    f"Недостаточно доступных средств: доступно {format_money(balance - reserved)} {CURRENCY_ALPHA.get(account['currency_code'], 'BYN')}, требуется {format_money(amount)}",
                )
            signatures = json.loads(row["signatures"])
            signer = int(body["signerId"])
            if any(int(item["signerId"]) == signer for item in signatures):
                raise BankError(
                    409, "ALREADY_SIGNED_BY_USER", "Этот подписант уже подписал документ"
                )
            otp_challenge_id = None
            if body["signType"] == "OTP_SMS":
                challenge = db.execute(
                    """SELECT * FROM otp_challenges
                    WHERE client_id=? AND document_id=? AND signer_id=? AND consumed_at IS NULL
                    ORDER BY issued_at DESC LIMIT 1""",
                    (client_id, document_id, signer),
                ).fetchone()
                if challenge is None:
                    raise BankError(
                        422,
                        "OTP_NOT_ISSUED",
                        "Для этого подписанта и версии документа не выпущен OTP",
                    )
                if int(challenge["document_version"]) != int(row["version"]):
                    raise BankError(
                        422,
                        "OTP_STALE",
                        "Документ изменился после выпуска OTP; запросите новый код",
                    )
                expires_at = datetime.fromisoformat(challenge["expires_at"])
                if expires_at <= datetime.now(UTC):
                    raise BankError(422, "OTP_EXPIRED", "Срок действия OTP истек")
                submitted_hash = hashlib.sha256(body["signature"].encode()).hexdigest()
                if not compare_digest(submitted_hash, challenge["code_hash"]):
                    raise BankError(422, "INVALID_OTP", "Неверный одноразовый код")
                otp_challenge_id = challenge["challenge_id"]
            signed_at = datetime.now(UTC).isoformat()
            signature_fingerprint = hashlib.sha256(body["signature"].encode()).hexdigest()
            signatures.append(
                {
                    "signerId": signer,
                    "postClientSignerId": body.get("postClientSignerId"),
                    "signType": body["signType"],
                    "signatureFingerprint": signature_fingerprint,
                    "signedAt": signed_at,
                    "documentVersion": int(row["version"]),
                }
            )
            needed = int(row["required_signatures"])
            if len(signatures) < needed:
                new_status = STATUS_SECOND_SIGNATURE
            else:
                new_status = STATUS_ACCEPTED
                attrs["COMMON_COLUMNS_DATE_RECEIVED"] = self._bank_datetime()
            db.execute(
                "UPDATE documents SET attributes=?,status=?,signatures=?,signed_at=? WHERE id=?",
                (_json(attrs), _json(new_status), _json(signatures), signed_at, document_id),
            )
            if otp_challenge_id is not None:
                db.execute(
                    "UPDATE otp_challenges SET consumed_at=? WHERE challenge_id=?",
                    (signed_at, otp_challenge_id),
                )
            self._audit(
                db,
                request_id,
                "human",
                "document.signed",
                client_id,
                document_id,
                {
                    "signerId": signer,
                    "signType": body["signType"],
                    "statusId": new_status["id"],
                    "documentVersion": int(row["version"]),
                    "profileUserId": actor_user_id,
                },
            )
            updated = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            awaiting_second = new_status["id"] == STATUS_SECOND_SIGNATURE["id"]
            available_after = format_money(
                max(
                    Decimal("0.00"),
                    balance - reserved - (Decimal("0.00") if awaiting_second else amount),
                )
            )
            self.mx.on_document_signed(
                db,
                updated,
                self.clients[client_id],
                self._counterparty_meta(client_id, attrs),
                self.today(),
                signer,
                signed_at,
                available_after,
                awaiting_second_signature=awaiting_second,
            )
            response = self._document_dict(updated)
            self._save_idempotency(
                db, idempotency_key, "documents.sign", request_hash, 200, response
            )
        return 200, response, False

    def set_document_status(
        self,
        document_id: int,
        status_id: int,
        request_id: str,
        business_description: str | None = None,
        execution_reference: str | None = None,
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        with self._transaction() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            if row is None:
                raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ id={document_id} не найден")
            current = json.loads(row["status"])
            if current["id"] == STATUS_EXECUTED["id"]:
                if status_id == STATUS_EXECUTED["id"]:
                    return self._document_dict(row)
                raise BankError(
                    409, "FINAL_STATUS", "Исполненный документ нельзя перевести в другой статус"
                )
            attrs = json.loads(row["attributes"])
            if status_id == STATUS_EXECUTED["id"]:
                if current["id"] != STATUS_ACCEPTED["id"]:
                    raise BankError(
                        409,
                        "INVALID_STATUS_TRANSITION",
                        "Исполнить можно только документ, принятый банком",
                    )
                account_number = attrs["COMMON_COLUMNS_CUSTOMER_ACCOUNT"]
                amount = _money(attrs["COMMON_COLUMNS_AMOUNT"])
                account = db.execute(
                    "SELECT balance FROM accounts WHERE account_number=?", (account_number,)
                ).fetchone()
                if account is None or Decimal(account["balance"]) < amount:
                    raise BankError(
                        409,
                        "INSUFFICIENT_FUNDS_AT_EXECUTION",
                        "На момент исполнения недостаточно средств",
                    )
                db.execute(
                    "UPDATE accounts SET balance=? WHERE account_number=?",
                    (format_money(Decimal(account["balance"]) - amount), account_number),
                )
                attrs["COMMON_COLUMNS_DATE_EXECUTION"] = self._bank_datetime()
                attrs["COMMON_COLUMNS_DOC_REFERENCE"] = (
                    execution_reference or f"MOCK{document_id:012d}"
                )
                db.execute(
                    """INSERT OR IGNORE INTO transactions
                    (id,document_id,client_id,account_number,direction,amount,currency_code,counterparty,purpose,transaction_date)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        str(uuid4()),
                        document_id,
                        int(row["client_id"]),
                        account_number,
                        str(attrs.get("COMMON_COLUMNS_DIRECTION", "OUT")),
                        format_money(amount),
                        str(attrs["COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE"]),
                        attrs.get("COMMON_COLUMNS_CONTRAGENT"),
                        attrs.get("PAYMENT_PURPOSE"),
                        self.today(),
                    ),
                )
                new_status = dict(STATUS_EXECUTED)
            elif status_id == STATUS_REJECTED["id"]:
                if current["id"] != STATUS_ACCEPTED["id"]:
                    raise BankError(
                        409,
                        "INVALID_STATUS_TRANSITION",
                        "Отклонить можно только документ, принятый банком",
                    )
                new_status = {
                    **STATUS_REJECTED,
                    "businessDescription": business_description or "Платеж отклонен банком",
                }
            else:
                raise BankError(400, "INVALID_STATUS", "Недопустимый статус")
            db.execute(
                "UPDATE documents SET attributes=?,status=? WHERE id=?",
                (_json(attrs), _json(new_status), document_id),
            )
            self._audit(
                db,
                request_id,
                "system",
                "document.status.changed",
                int(row["client_id"]),
                document_id,
                {
                    "from": current["id"],
                    "to": status_id,
                    "profileUserId": actor_user_id,
                },
            )
            updated = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            doc_client_id = int(row["client_id"])
            cp_meta = self._counterparty_meta(doc_client_id, attrs)
            if status_id == STATUS_EXECUTED["id"]:
                balance_after = self._account_available(db, attrs["COMMON_COLUMNS_CUSTOMER_ACCOUNT"])
                self.mx.on_document_executed(
                    db,
                    updated,
                    self.clients[doc_client_id],
                    cp_meta,
                    self.today(),
                    balance_after,
                )
            elif status_id == STATUS_REJECTED["id"]:
                balance_after = self._account_available(
                    db, attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT")
                )
                self.mx.on_document_rejected(
                    db,
                    updated,
                    self.clients[doc_client_id],
                    cp_meta,
                    self.today(),
                    balance_after,
                )
            return self._document_dict(updated)

    def set_signature_policy(
        self,
        document_id: int,
        required_signatures: int,
        request_id: str,
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        with self._transaction() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            if row is None:
                raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ id={document_id} не найден")
            current = json.loads(row["status"])
            if current["id"] not in (STATUS_DRAFT["id"], STATUS_READY["id"]):
                raise BankError(
                    409,
                    "DOCUMENT_LOCKED",
                    "Политику подписания нельзя менять после начала подписания",
                )
            if json.loads(row["signatures"]):
                raise BankError(
                    409, "DOCUMENT_ALREADY_SIGNED", "Для подписанного документа политика неизменна"
                )
            db.execute(
                "UPDATE documents SET required_signatures=? WHERE id=?",
                (required_signatures, document_id),
            )
            self._audit(
                db,
                request_id,
                "system",
                "document.signature_policy.changed",
                int(row["client_id"]),
                document_id,
                {
                    "requiredSignatures": required_signatures,
                    "profileUserId": actor_user_id,
                },
            )
            updated = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            return self._document_dict(updated)

    def transactions(
        self,
        account_number: str,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        direction: str | None = None,
        counterparty: str | None = None,
        min_amount: Decimal | None = None,
        max_amount: Decimal | None = None,
        text: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        account = self.account(account_number)
        with self._lock:
            rows = self.connection.execute(
                "SELECT * FROM transactions WHERE account_number=? ORDER BY transaction_date DESC,id",
                (account_number,),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            amount = Decimal(item["amount"])
            tx_date = self._parse_any_date(item["transaction_date"])
            if date_from and (tx_date is None or tx_date < date_from):
                continue
            if date_to and (tx_date is None or tx_date > date_to):
                continue
            if direction and item["direction"].upper() != direction.upper():
                continue
            if (
                counterparty
                and counterparty.casefold() not in str(item["counterparty"] or "").casefold()
            ):
                continue
            if min_amount is not None and amount < min_amount:
                continue
            if max_amount is not None and amount > max_amount:
                continue
            if (
                text
                and text.casefold()
                not in f"{item['counterparty'] or ''} {item['purpose'] or ''}".casefold()
            ):
                continue
            result.append(
                {
                    "id": item["id"],
                    "documentId": item["document_id"],
                    "accountNumber": account_number,
                    "clientId": int(account["client_id"]),
                    "date": item["transaction_date"],
                    "amount": format_money(amount),
                    "currency": CURRENCY_ALPHA.get(item["currency_code"], item["currency_code"]),
                    "direction": item["direction"],
                    "counterparty": item["counterparty"],
                    "purpose": item["purpose"],
                }
            )
        return result[offset : offset + limit]

    def obligations_for(self, client_id: int) -> list[dict[str, Any]]:
        self.client(client_id)
        return json.loads(_json(self.obligations.get(client_id, [])))

    def audit_events(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.connection.execute(
                "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            {
                "id": row["id"],
                "requestId": row["request_id"],
                "actor": row["actor"],
                "action": row["action"],
                "clientId": row["client_id"],
                "documentId": row["document_id"],
                "timestamp": row["timestamp"],
                "details": json.loads(row["details"]),
            }
            for row in rows
        ]

    def _validate_document_attributes(self, client_id: int, attrs: dict[str, Any]) -> None:
        account_number = attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT")
        if account_number:
            account = self.connection.execute(
                "SELECT client_id,currency_code FROM accounts WHERE account_number=?",
                (account_number,),
            ).fetchone()
            if account is None or int(account["client_id"]) != client_id:
                raise BankError(
                    422, "INVALID_DEBIT_ACCOUNT", "Счет списания не найден у этого клиента"
                )
            code = attrs.get("COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE")
            if code and str(code) != str(account["currency_code"]):
                raise BankError(
                    422, "CURRENCY_MISMATCH", "Валюта документа не совпадает с валютой счета"
                )
            attrs.setdefault("COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE", str(account["currency_code"]))
        amount = attrs.get("COMMON_COLUMNS_AMOUNT")
        if amount not in (None, ""):
            attrs["COMMON_COLUMNS_AMOUNT"] = format_money(_money(amount))
        doc_date = attrs.get("COMMON_COLUMNS_DOC_DATE")
        if doc_date:
            try:
                datetime.strptime(str(doc_date), "%d.%m.%Y")
            except ValueError as exc:
                raise BankError(
                    422, "INVALID_DOCUMENT_DATE", "Дата документа должна иметь формат DD.MM.YYYY"
                ) from exc
        if attrs.get("PAYMENT_PURPOSE") and len(str(attrs["PAYMENT_PURPOSE"])) > 210:
            raise BankError(
                422, "PURPOSE_TOO_LONG", "Назначение платежа не должно превышать 210 символов"
            )
        counterparty_account = attrs.get("COMMON_COLUMNS_CONTRAGENT_ACCOUNT")
        if counterparty_account:
            self._validate_iban(str(counterparty_account))
        if attrs.get("COMMON_COLUMNS_CONTRAGENT_BANK_BIC"):
            bic = str(attrs["COMMON_COLUMNS_CONTRAGENT_BANK_BIC"])
            if not (len(bic) in (8, 11) and bic.isalnum()):
                raise BankError(
                    422, "INVALID_BIC", "БИК должен содержать 8 или 11 буквенно-цифровых символов"
                )
        customer = self.clients[client_id]
        if attrs.get("COMMON_COLUMNS_CUSTOMER_UNP") not in (None, customer["unp"]):
            raise BankError(
                422, "CUSTOMER_UNP_MISMATCH", "УНП плательщика не совпадает с профилем клиента"
            )

    def _validate_signature(self, body: dict[str, Any]) -> None:
        if body["signType"] == "OTP_SMS":
            if body["signature"] != self.otp_code:
                raise BankError(422, "INVALID_OTP", "Неверный или истекший одноразовый код")
        elif body["signType"] == "GOS_ECP":
            import base64
            import binascii

            if not body.get("certificateSerial"):
                raise BankError(
                    400, "CERTIFICATE_REQUIRED", "Для GOS_ECP обязателен certificateSerial"
                )
            try:
                base64.b64decode(body["signature"], validate=True)
            except (binascii.Error, ValueError) as exc:
                raise BankError(
                    400, "INVALID_SIGNATURE_FORMAT", "Подпись должна быть корректной строкой Base64"
                ) from exc

    def _document_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        attrs = json.loads(row["attributes"])
        return {
            "id": int(row["id"]),
            "docType": row["doc_type"],
            "attributes": [{"enumName": key, "value": attrs[key]} for key in sorted(attrs)],
            "status": json.loads(row["status"]),
            "customerCreatorId": int(row["customer_creator_id"]),
            "postClientCreatorId": row["post_client_creator_id"],
            "serviceType": row["service_type"],
            "isFavorite": bool(row["is_favorite"]),
        }

    def _parse_doc_date(self, value: Any) -> date | None:
        if not value:
            return None
        try:
            return datetime.strptime(str(value), "%d.%m.%Y").date()
        except ValueError:
            return self._parse_any_date(str(value))

    def _parse_any_date(self, value: str) -> date | None:
        for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%Y %H:%M:%S"):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError:
            return None

    def _bank_datetime(self) -> str:
        return self._now().strftime("%d.%m.%Y %H:%M:%S")

    def _validate_idempotency_key(self, value: str) -> None:
        if not value or len(value) > 128:
            raise BankError(
                400, "IDEMPOTENCY_KEY_REQUIRED", "Требуется корректный X-Idempotency-Key"
            )
        try:
            UUID(value)
        except ValueError as exc:
            raise BankError(
                400, "INVALID_IDEMPOTENCY_KEY", "X-Idempotency-Key должен быть UUID"
            ) from exc

    def _idempotent_result(
        self,
        db: sqlite3.Connection,
        key: str,
        operation: str,
        request_hash: str,
    ) -> tuple[int, dict[str, Any]] | None:
        row = db.execute("SELECT * FROM idempotency WHERE key=?", (key,)).fetchone()
        if row is None:
            return None
        if row["operation"] != operation or row["request_hash"] != request_hash:
            raise BankError(
                409,
                "IDEMPOTENCY_CONFLICT",
                "X-Idempotency-Key уже использован с другими параметрами",
            )
        return int(row["status_code"]), json.loads(row["response"])

    def _save_idempotency(
        self,
        db: sqlite3.Connection,
        key: str,
        operation: str,
        request_hash: str,
        status_code: int,
        response: dict[str, Any],
    ) -> None:
        db.execute(
            "INSERT INTO idempotency(key,operation,request_hash,status_code,response) VALUES(?,?,?,?,?)",
            (key, operation, request_hash, status_code, _json(response)),
        )

    def _audit(
        self,
        db: sqlite3.Connection,
        request_id: str,
        actor: str,
        action: str,
        client_id: int | None,
        document_id: int | None,
        details: dict[str, Any],
    ) -> None:
        db.execute(
            """INSERT INTO audit_events(request_id,actor,action,client_id,document_id,timestamp,details)
            VALUES(?,?,?,?,?,?,?)""",
            (
                request_id,
                actor,
                action,
                client_id,
                document_id,
                datetime.now(UTC).isoformat(),
                _json(details),
            ),
        )

    def _counterparty_meta(self, client_id: int, attrs: dict[str, Any]) -> dict[str, Any] | None:
        account = attrs.get("COMMON_COLUMNS_CONTRAGENT_ACCOUNT")
        name = attrs.get("COMMON_COLUMNS_CONTRAGENT")
        for cp_id in self.client_counterparty_ids.get(client_id, []):
            cp = self.counterparties.get(cp_id)
            if cp is None:
                continue
            if account and cp.get("account") == account and (not name or cp.get("name") == name):
                return cp
        for cp_id in self.client_counterparty_ids.get(client_id, []):
            cp = self.counterparties.get(cp_id)
            if cp and name and cp.get("name") == name:
                return cp
        return None

    def _account_available(self, db: sqlite3.Connection, account_number: str | None) -> str:
        if not account_number:
            return "0.00"
        row = db.execute(
            "SELECT balance FROM accounts WHERE account_number=?", (account_number,)
        ).fetchone()
        if row is None:
            return "0.00"
        balance = Decimal(row["balance"])
        reserved = Decimal("0.00")
        accepted_rows = db.execute(
            "SELECT attributes FROM documents WHERE status IN (?,?)",
            (_json(STATUS_ACCEPTED), _json(STATUS_SECOND_SIGNATURE)),
        ).fetchall()
        for document in accepted_rows:
            doc_attrs = json.loads(document["attributes"])
            if doc_attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT") == account_number:
                reserved += Decimal(str(doc_attrs.get("COMMON_COLUMNS_AMOUNT") or "0"))
        return format_money(max(Decimal("0.00"), balance - reserved))

    def get_mx_payment(self, client_id: int, document_id: int) -> dict[str, Any]:
        self.client(client_id)
        with self._lock:
            return self.mx.get_summary(self.connection, client_id, document_id)

    def get_mx_xml(self, client_id: int, document_id: int, version: str) -> bytes:
        self.client(client_id)
        with self._lock:
            return self.mx.get_xml(self.connection, client_id, document_id, version)

    def get_mx_events(
        self, client_id: int, document_id: int, after: int = 0
    ) -> list[dict[str, Any]]:
        self.client(client_id)
        with self._lock:
            return self.mx.get_events(self.connection, client_id, document_id, after)

    def advance_mx_payment(
        self,
        document_id: int,
        request_id: str,
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        with self._transaction() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            if row is None:
                raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ id={document_id} не найден")
            client_id = int(row["client_id"])
            attrs = json.loads(row["attributes"])
            account_number = attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT")
            current_avail = self._account_available(db, account_number)

            def on_credit(conn: sqlite3.Connection, doc_id: int) -> str:
                doc = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
                doc_attrs = json.loads(doc["attributes"])
                acct_num = doc_attrs["COMMON_COLUMNS_CUSTOMER_ACCOUNT"]
                amount = _money(doc_attrs["COMMON_COLUMNS_AMOUNT"])
                acct = conn.execute(
                    "SELECT balance FROM accounts WHERE account_number=?", (acct_num,)
                ).fetchone()
                if acct is None or Decimal(acct["balance"]) < amount:
                    raise BankError(
                        409,
                        "INSUFFICIENT_FUNDS_AT_EXECUTION",
                        "На момент исполнения недостаточно средств",
                    )
                new_bal = format_money(Decimal(acct["balance"]) - amount)
                conn.execute(
                    "UPDATE accounts SET balance=? WHERE account_number=?",
                    (new_bal, acct_num),
                )
                doc_attrs["COMMON_COLUMNS_DATE_EXECUTION"] = self._bank_datetime()
                doc_attrs["COMMON_COLUMNS_DOC_REFERENCE"] = f"MX{doc_id:012d}"
                conn.execute(
                    """INSERT OR IGNORE INTO transactions
                    (id,document_id,client_id,account_number,direction,amount,currency_code,counterparty,purpose,transaction_date)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        str(uuid4()),
                        doc_id,
                        int(doc["client_id"]),
                        acct_num,
                        str(doc_attrs.get("COMMON_COLUMNS_DIRECTION", "OUT")),
                        format_money(amount),
                        str(doc_attrs["COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE"]),
                        doc_attrs.get("COMMON_COLUMNS_CONTRAGENT"),
                        doc_attrs.get("PAYMENT_PURPOSE"),
                        self.today(),
                    ),
                )
                conn.execute(
                    "UPDATE documents SET attributes=?,status=? WHERE id=?",
                    (_json(doc_attrs), _json(STATUS_EXECUTED), doc_id),
                )
                return self._account_available(conn, acct_num)

            def on_reject_or_return(conn: sqlite3.Connection, doc_id: int, reason_code: str) -> str:
                doc = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
                doc_attrs = json.loads(doc["attributes"])
                acct_num = doc_attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT")
                rejected = {
                    **STATUS_REJECTED,
                    "businessDescription": reason_code,
                }
                conn.execute(
                    "UPDATE documents SET status=? WHERE id=?",
                    (_json(rejected), doc_id),
                )
                return self._account_available(conn, acct_num)

            summary = self.mx.advance_one_stage(
                db,
                row,
                self.clients[client_id],
                self._counterparty_meta(client_id, attrs),
                self.today(),
                current_avail,
                on_credit,
                on_reject_or_return,
            )
            self._audit(
                db,
                request_id,
                "system",
                "document.mx.advanced",
                client_id,
                document_id,
                {"mxStatus": summary["status"], "profileUserId": actor_user_id},
            )
            return summary

    def review_mx_payment(
        self,
        document_id: int,
        actor_id: int,
        approved: bool,
        evidence_type: str,
        reference: str,
        request_id: str,
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        with self._transaction() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            if row is None:
                raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ id={document_id} не найден")
            client_id = int(row["client_id"])
            attrs = json.loads(row["attributes"])
            account_number = attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT")
            avail = self._account_available(db, account_number)

            def on_approved(conn: sqlite3.Connection, doc_id: int) -> None:
                conn.execute(
                    "UPDATE documents SET status=? WHERE id=?",
                    (_json(STATUS_ACCEPTED), doc_id),
                )

            def on_rejected(conn: sqlite3.Connection, doc_id: int, message: str) -> None:
                conn.execute(
                    "UPDATE documents SET status=? WHERE id=?",
                    (_json({**STATUS_REJECTED, "businessDescription": message}), doc_id),
                )

            summary = self.mx.review_held(
                db,
                row,
                self.clients[client_id],
                self._counterparty_meta(client_id, attrs),
                self.today(),
                actor_id,
                approved,
                evidence_type,
                reference,
                avail,
                on_approved,
                on_rejected,
            )
            self._audit(
                db,
                request_id,
                "human",
                "document.mx.reviewed",
                client_id,
                document_id,
                {
                    "approved": approved,
                    "evidenceType": evidence_type,
                    "reference": reference,
                    "profileUserId": actor_user_id,
                },
            )
            return summary

    def cancel_draft(
        self,
        client_id: int,
        document_id: int,
        expected_version: int,
        request_id: str,
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        self.client(client_id)
        with self._transaction() as db:
            row = db.execute(
                "SELECT * FROM documents WHERE id=? AND client_id=?",
                (document_id, client_id),
            ).fetchone()
            if row is None:
                raise BankError(404, "DOCUMENT_NOT_FOUND", f"Документ id={document_id} не найден")
            if int(row["version"]) != expected_version:
                raise BankError(
                    409, "DOCUMENT_VERSION_CONFLICT", "Версия документа устарела"
                )
            current = json.loads(row["status"])
            if current["id"] not in (STATUS_DRAFT["id"], STATUS_READY["id"]):
                raise BankError(
                    409,
                    "DOCUMENT_LOCKED",
                    f"Документ id={document_id} нельзя отменить в статусе «{current['name']}»",
                )
            cancelled_status = {
                **STATUS_REJECTED,
                "businessDescription": "Черновик отменен пользователем",
            }
            db.execute(
                "UPDATE documents SET status=?, version=version+1 WHERE id=?",
                (_json(cancelled_status), document_id),
            )
            db.execute(
                "UPDATE otp_challenges SET consumed_at=? WHERE client_id=? AND document_id=? AND consumed_at IS NULL",
                (datetime.now(UTC).isoformat(), client_id, document_id),
            )
            updated = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            attrs = json.loads(updated["attributes"])
            avail = self._account_available(db, attrs.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT"))
            self.mx.on_document_cancelled(
                db,
                updated,
                self.clients[client_id],
                self._counterparty_meta(client_id, attrs),
                self.today(),
                avail,
            )
            self._audit(
                db,
                request_id,
                "human",
                "document.draft.cancelled",
                client_id,
                document_id,
                {"profileUserId": actor_user_id, "draftVersion": expected_version},
            )
            return self._document_dict(updated)

    def next_outbox_events(self, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.connection.execute(
                """SELECT id, event_id, run_id, topic, envelope
                   FROM bank_outbox WHERE published_at IS NULL ORDER BY id LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def acknowledge_outbox_event(self, event_id: str) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE bank_outbox SET published_at=? WHERE event_id=? AND published_at IS NULL",
                (datetime.now(UTC).isoformat(), event_id),
            )

    def list_outbox(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.connection.execute(
                """SELECT id, event_id, run_id, topic, envelope, created_at, published_at
                   FROM bank_outbox ORDER BY id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "eventId": row["event_id"],
                "runId": row["run_id"],
                "topic": row["topic"],
                "createdAt": row["created_at"],
                "publishedAt": row["published_at"],
                "envelope": json.loads(row["envelope"]),
            }
            for row in rows
        ]
