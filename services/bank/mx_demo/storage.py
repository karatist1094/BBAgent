import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from .domain import (
    DEMO_CLIENT_ID,
    Actor,
    Party,
    PaymentData,
    PaymentError,
    fixture_party,
)


def encode(data: object) -> str:
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def payment_data(row: sqlite3.Row) -> PaymentData:
    data = json.loads(row["data"])
    return PaymentData(
        Party(**data["payer"]),
        Party(**data["recipient"]),
        data["amount_minor"],
        data["purpose"],
        data["execution_date"],
    )


def document_digest(payment: sqlite3.Row) -> bytes:
    contract = {
        "payment_id": payment["payment_id"],
        "draft_version": payment["draft_version"],
        "document_date": payment["document_date"],
        "client_id": payment["client_id"],
        "currency": "BYN",
        "data": asdict(payment_data(payment)),
    }
    return sha256(encode(contract).encode("utf-8")).digest()


class Storage:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as connection:
            connection.executescript(
                Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            )
        self.seed()

    @contextmanager
    def transaction(self, *, write: bool = False):
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            if write:
                connection.execute("BEGIN IMMEDIATE")
            else:
                connection.execute("BEGIN")
            yield connection
            if write:
                connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def seed(self) -> None:
        parties = (
            (
                fixture_party("ИП Альфа", "AAAA", 1),
                DEMO_CLIENT_ID,
                1,
                300_000,
                150_000_000,
            ),
            (
                fixture_party("ООО Бета и Гамма", "BBBB", 1),
                "recipient",
                1,
                0,
                150_000_000,
            ),
            (fixture_party("ООО Контракт", "BBBB", 2), "recipient", 1, 0, 150_000_000),
            (
                fixture_party("ООО Закрытый счёт", "BBBB", 3),
                "recipient",
                0,
                0,
                150_000_000,
            ),
            (
                fixture_party("ООО Контроль BISS", "BBBB", 4),
                "recipient",
                1,
                0,
                150_000_000,
            ),
            (
                fixture_party("ИП Демонстрация BISS", "AAAA", 2),
                DEMO_CLIENT_ID,
                1,
                100_000_000,
                150_000_000,
            ),
        )
        with self.transaction(write=True) as db:
            db.executemany(
                "INSERT OR IGNORE INTO banks(bic) VALUES (?)",
                [("AAAABY2X",), ("BBBBBY2X",)],
            )
            db.executemany(
                """INSERT OR IGNORE INTO accounts(iban, bic, client_id, owner, active, balance_minor, limit_minor)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [
                    (p.iban, p.bic, client, p.name, active, balance, limit)
                    for p, client, active, balance, limit in parties
                ],
            )
            db.executemany(
                "INSERT OR IGNORE INTO counterparties(id, client_id, iban, screening) VALUES (?, ?, ?, ?)",
                [
                    ("regular", DEMO_CLIENT_ID, parties[1][0].iban, "PASS"),
                    ("review", DEMO_CLIENT_ID, parties[2][0].iban, "REVIEW"),
                    ("closed", DEMO_CLIENT_ID, parties[3][0].iban, "PASS"),
                    ("biss-reject", DEMO_CLIENT_ID, parties[4][0].iban, "BISS_REJECT"),
                ],
            )


def owned_payment(db: sqlite3.Connection, actor: Actor, payment_id: str) -> sqlite3.Row:
    row = db.execute(
        "SELECT * FROM payments WHERE client_id = ? AND payment_id = ?",
        (actor.client_id, payment_id),
    ).fetchone()
    if row is None:
        raise PaymentError(404, "PAYMENT_NOT_FOUND", "Платёж не найден.")
    return row


def owned_account(db: sqlite3.Connection, client_id: str, iban: str) -> sqlite3.Row:
    row = db.execute(
        "SELECT * FROM accounts WHERE client_id = ? AND iban = ?", (client_id, iban)
    ).fetchone()
    if row is None:
        raise PaymentError(422, "ACCOUNT_NOT_FOUND", "Счёт списания недоступен.")
    return row


def counterparty(
    db: sqlite3.Connection, client_id: str, recipient_id: str
) -> sqlite3.Row:
    row = db.execute(
        """SELECT a.*, c.screening FROM counterparties c JOIN accounts a ON a.iban = c.iban
           WHERE c.client_id = ? AND c.id = ?""",
        (client_id, recipient_id),
    ).fetchone()
    if row is None:
        raise PaymentError(
            422, "RECIPIENT_NOT_FOUND", "Получатель не найден в справочнике клиента."
        )
    return row


def account_party(account: sqlite3.Row) -> Party:
    return Party(account["owner"], account["iban"], account["bic"])
