import json
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from app.store import normalize_pg_url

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


def payment_data(row: dict) -> PaymentData:
    data = json.loads(row["data"])
    return PaymentData(
        Party(**data["payer"]),
        Party(**data["recipient"]),
        data["amount_minor"],
        data["purpose"],
        data["execution_date"],
    )


def document_digest(payment: dict) -> bytes:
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
    def __init__(self, database_url: str, schema: str = "mx_demo"):
        self.database_url = normalize_pg_url(database_url)
        self.schema = schema
        with self.transaction(write=True) as db:
            db.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
            db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        self.seed()

    @contextmanager
    def transaction(self, *, write: bool = False):
        with psycopg.connect(self.database_url, row_factory=dict_row) as db:
            db.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(self.schema)))
            if write:
                db.execute("SELECT pg_advisory_xact_lock(73910423, hashtext(%s))", (self.schema,))
            yield db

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
        with self.transaction(write=True) as db, db.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO banks(bic) VALUES (%s) ON CONFLICT (bic) DO NOTHING",
                [("AAAABY2X",), ("BBBBBY2X",)],
            )
            cursor.executemany(
                """INSERT INTO accounts(iban, bic, client_id, owner, active, balance_minor, limit_minor)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (iban) DO NOTHING""",
                [
                    (p.iban, p.bic, client, p.name, active, balance, limit)
                    for p, client, active, balance, limit in parties
                ],
            )
            cursor.executemany(
                "INSERT INTO counterparties(id, client_id, iban, screening) VALUES (%s, %s, %s, %s) ON CONFLICT (client_id, id) DO NOTHING",
                [
                    ("regular", DEMO_CLIENT_ID, parties[1][0].iban, "PASS"),
                    ("review", DEMO_CLIENT_ID, parties[2][0].iban, "REVIEW"),
                    ("closed", DEMO_CLIENT_ID, parties[3][0].iban, "PASS"),
                    ("biss-reject", DEMO_CLIENT_ID, parties[4][0].iban, "BISS_REJECT"),
                ],
            )


def owned_payment(db: psycopg.Connection[dict], actor: Actor, payment_id: str) -> dict:
    row = db.execute(
        "SELECT * FROM payments WHERE client_id = %s AND payment_id = %s",
        (actor.client_id, payment_id),
    ).fetchone()
    if row is None:
        raise PaymentError(404, "PAYMENT_NOT_FOUND", "Платёж не найден.")
    return row


def owned_account(db: psycopg.Connection[dict], client_id: str, iban: str) -> dict:
    row = db.execute(
        "SELECT * FROM accounts WHERE client_id = %s AND iban = %s", (client_id, iban)
    ).fetchone()
    if row is None:
        raise PaymentError(422, "ACCOUNT_NOT_FOUND", "Счёт списания недоступен.")
    return row


def counterparty(
    db: psycopg.Connection[dict], client_id: str, recipient_id: str
) -> dict:
    row = db.execute(
        """SELECT a.*, c.screening FROM counterparties c JOIN accounts a ON a.iban = c.iban
           WHERE c.client_id = %s AND c.id = %s""",
        (client_id, recipient_id),
    ).fetchone()
    if row is None:
        raise PaymentError(
            422, "RECIPIENT_NOT_FOUND", "Получатель не найден в справочнике клиента."
        )
    return row


def account_party(account: dict) -> Party:
    return Party(account["owner"], account["iban"], account["bic"])
