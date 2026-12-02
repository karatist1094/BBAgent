import hmac
from datetime import UTC, datetime, timedelta

import psycopg

from .domain import PaymentData, Status, utc_text, valid_iban
from .events import transition
from .mx import PAIN, REPORT, RETURN, TRANSFER, InvalidMx, MxCodec
from .storage import Storage, counterparty, document_digest, owned_account, payment_data


def failure_reason(
    db: psycopg.Connection[dict], client_id: str, data: PaymentData
) -> str | None:
    payer = owned_account(db, client_id, data.payer.iban)
    if not payer["active"]:
        return "ACCOUNT_INACTIVE"
    if data.amount_minor > payer["limit_minor"]:
        return "PAYMENT_LIMIT"
    if data.amount_minor > payer["balance_minor"] - payer["reserved_minor"]:
        return "INSUFFICIENT_FUNDS"
    return None


def validate_requisites(db: psycopg.Connection[dict], data: PaymentData) -> bool:
    for party in (data.payer, data.recipient):
        if not valid_iban(party.iban) or party.iban[4:8] != party.bic[:4]:
            return False
        if (
            db.execute("SELECT bic FROM banks WHERE bic = %s", (party.bic,)).fetchone()
            is None
        ):
            return False
    return data.payer.bic != data.recipient.bic


def add_mx(
    db: psycopg.Connection[dict], payment_id: str, version: str, at: str, xml: bytes
) -> None:
    db.execute(
        "INSERT INTO mx_messages(payment_id, version, created_at, xml) VALUES (%s, %s, %s, %s)",
        (payment_id, version, at, xml),
    )


def book(
    db: psycopg.Connection[dict],
    payment_id: str,
    entry_type: str,
    iban: str,
    amount: int,
    at: str,
) -> None:
    db.execute(
        "INSERT INTO ledger(payment_id, entry_type, iban, amount_minor, booked_at) VALUES (%s, %s, %s, %s, %s)",
        (payment_id, entry_type, iban, amount, at),
    )
    db.execute(
        "UPDATE accounts SET balance_minor = balance_minor + %s WHERE iban = %s",
        (amount, iban),
    )


class Workflow:
    def __init__(self, storage: Storage, codec: MxCodec, *, delay: float = 0.75):
        self.storage = storage
        self.codec = codec
        self.delay = timedelta(seconds=delay)
        self.stages = {
            "ABS_VALIDATE": (Status.SIGNED, self._validate),
            "ABS_APPROVE": (Status.HELD, self._accept),
            "BISS_SEND": (Status.ACCEPTED, self._send),
            "BISS_SETTLE": (Status.SENT, self._settle),
            "RECIPIENT_PROCESS": (Status.SETTLED, self._recipient),
            "BISS_RETURN": (Status.RETURN_PENDING, self._return),
            "RECONCILE_CREDIT": (Status.CREDITED, self._reconcile),
            "RECONCILE_RETURN": (Status.RETURNED, self._reconcile),
        }

    def enqueue(
        self, db: psycopg.Connection[dict], payment_id: str, stage: str, now: datetime
    ) -> None:
        db.execute(
            "INSERT INTO payment_jobs(payment_id, stage, available_at) VALUES (%s, %s, %s)",
            (payment_id, stage, (now + self.delay).timestamp()),
        )

    def advance_one(self) -> bool:
        with self.storage.transaction(write=True) as db:
            now = datetime.now(UTC)
            job = db.execute(
                """SELECT * FROM payment_jobs WHERE processed_at IS NULL AND available_at <= %s
                   ORDER BY available_at, job_id LIMIT 1""",
                (now.timestamp(),),
            ).fetchone()
            if job is None:
                return False
            payment = db.execute(
                "SELECT * FROM payments WHERE payment_id = %s",
                (job["payment_id"],),
            ).fetchone()
            expected, process = self.stages[job["stage"]]
            if payment["status"] == expected:
                process(db, payment, payment_data(payment), now)
            db.execute(
                "UPDATE payment_jobs SET processed_at = %s WHERE job_id = %s",
                (utc_text(now), job["job_id"]),
            )
            return True

    def _matches(self, db, payment, data, version, render) -> bool:
        row = db.execute(
            "SELECT xml, created_at FROM mx_messages WHERE payment_id = %s AND version = %s",
            (payment["payment_id"], version),
        ).fetchone()
        if row is None:
            return False
        try:
            self.codec.assert_matches(
                version,
                row["xml"],
                render(data, payment["payment_id"], row["created_at"]),
            )
        except InvalidMx:
            return False
        return True

    def _validate(self, db, payment, data, now):
        at = utc_text(now)
        if not hmac.compare_digest(payment["signed_digest"], document_digest(payment)):
            transition(
                db, payment, Status.REJECTED, at, reason="DOCUMENT_CHANGED", stage="АБС"
            )
            return
        if not validate_requisites(db, data) or not self._matches(
            db, payment, data, PAIN, self.codec.initiation
        ):
            transition(
                db, payment, Status.REJECTED, at, reason="INVALID_MX", stage="АБС"
            )
            return
        reason = failure_reason(db, payment["client_id"], data)
        if reason:
            transition(db, payment, Status.REJECTED, at, reason=reason, stage="АБС")
            return
        recipient = counterparty(db, payment["client_id"], payment["recipient_id"])
        if recipient["screening"] == "REVIEW":
            transition(db, payment, Status.HELD, at, reason="DOCUMENT_REVIEW")
            return
        self._accept(db, payment, data, now)

    def _accept(self, db, payment, data, now):
        at = utc_text(now)
        reason = failure_reason(db, payment["client_id"], data)
        if reason:
            transition(db, payment, Status.REJECTED, at, reason=reason, stage="АБС")
            return
        payment_id = payment["payment_id"]
        transfer = self.codec.transfer(data, payment_id, at)
        book(db, payment_id, "DEBIT", data.payer.iban, -data.amount_minor, at)
        add_mx(db, payment_id, TRANSFER, at, transfer)
        db.execute(
            "UPDATE payments SET accepted_at = %s WHERE payment_id = %s", (at, payment_id)
        )
        transition(db, payment, Status.ACCEPTED, at)
        self.enqueue(db, payment_id, "BISS_SEND", now)

    def _send(self, db, payment, data, now):
        transition(db, payment, Status.SENT, utc_text(now))
        self.enqueue(db, payment["payment_id"], "BISS_SETTLE", now)

    def _settle(self, db, payment, data, now):
        at = utc_text(now)
        payment_id = payment["payment_id"]
        recipient = counterparty(db, payment["client_id"], payment["recipient_id"])
        reason = None
        if not validate_requisites(db, data) or not self._matches(
            db, payment, data, TRANSFER, self.codec.transfer
        ):
            reason = "INVALID_MX"
        elif recipient["screening"] == "BISS_REJECT":
            reason = "PURPOSE_NOT_ALLOWED"
        add_mx(
            db,
            payment_id,
            REPORT,
            at,
            self.codec.report(payment_id, at, accepted=reason is None),
        )
        if reason:
            book(db, payment_id, "REVERSAL", data.payer.iban, data.amount_minor, at)
            transition(db, payment, Status.REJECTED, at, reason=reason, stage="BISS")
            return
        db.execute(
            """INSERT INTO settlements(payment_id, direction, debit_bic, credit_bic, amount_minor, settled_at)
               VALUES (%s, 'FORWARD', %s, %s, %s, %s)""",
            (payment_id, data.payer.bic, data.recipient.bic, data.amount_minor, at),
        )
        db.execute(
            "UPDATE payments SET settled_at = %s WHERE payment_id = %s", (at, payment_id)
        )
        transition(db, payment, Status.SETTLED, at)
        self.enqueue(db, payment_id, "RECIPIENT_PROCESS", now)

    def _recipient(self, db, payment, data, now):
        at = utc_text(now)
        payment_id = payment["payment_id"]
        recipient = counterparty(db, payment["client_id"], payment["recipient_id"])
        if not recipient["active"]:
            add_mx(
                db,
                payment_id,
                RETURN,
                at,
                self.codec.payment_return(data, payment_id, at),
            )
            transition(db, payment, Status.RETURN_PENDING, at, reason="ACCOUNT_CLOSED")
            self.enqueue(db, payment_id, "BISS_RETURN", now)
            return
        book(db, payment_id, "CREDIT", data.recipient.iban, data.amount_minor, at)
        db.execute(
            "UPDATE payments SET credited_at = %s WHERE payment_id = %s", (at, payment_id)
        )
        transition(db, payment, Status.CREDITED, at)
        self.enqueue(db, payment_id, "RECONCILE_CREDIT", now)

    def _return(self, db, payment, data, now):
        at = utc_text(now)
        payment_id = payment["payment_id"]
        if not self._matches(db, payment, data, RETURN, self.codec.payment_return):
            db.execute(
                "UPDATE payments SET reconciliation = 'EXCEPTION' WHERE payment_id = %s",
                (payment_id,),
            )
            transition(
                db,
                payment,
                Status.RETURN_PENDING,
                at,
                reason="INVALID_MX",
                stage="Сверка",
            )
            return
        db.execute(
            """INSERT INTO settlements(payment_id, direction, debit_bic, credit_bic, amount_minor, settled_at)
               VALUES (%s, 'RETURN', %s, %s, %s, %s)""",
            (payment_id, data.recipient.bic, data.payer.bic, data.amount_minor, at),
        )
        book(db, payment_id, "RETURN", data.payer.iban, data.amount_minor, at)
        db.execute(
            "UPDATE payments SET returned_at = %s WHERE payment_id = %s", (at, payment_id)
        )
        transition(db, payment, Status.RETURNED, at, reason="ACCOUNT_CLOSED")
        self.enqueue(db, payment_id, "RECONCILE_RETURN", now)

    def _reconcile(self, db, payment, data, now):
        payment_id = payment["payment_id"]
        entries = {
            row["entry_type"]: (row["iban"], row["amount_minor"])
            for row in db.execute(
                "SELECT entry_type, iban, amount_minor FROM ledger WHERE payment_id = %s LIMIT 4",
                (payment_id,),
            )
        }
        placements = {
            row["direction"]: (row["debit_bic"], row["credit_bic"], row["amount_minor"])
            for row in db.execute(
                "SELECT direction, debit_bic, credit_bic, amount_minor FROM settlements WHERE payment_id = %s LIMIT 2",
                (payment_id,),
            )
        }
        returned = payment["status"] == Status.RETURNED
        expected_entries = {
            "DEBIT": (data.payer.iban, -data.amount_minor),
            "RETURN" if returned else "CREDIT": (
                data.payer.iban if returned else data.recipient.iban,
                data.amount_minor,
            ),
        }
        expected_placements = {
            "FORWARD": (data.payer.bic, data.recipient.bic, data.amount_minor)
        }
        if returned:
            expected_placements["RETURN"] = (
                data.recipient.bic,
                data.payer.bic,
                data.amount_minor,
            )
        report = db.execute(
            "SELECT xml, created_at FROM mx_messages WHERE payment_id = %s AND version = %s",
            (payment_id, REPORT),
        ).fetchone()
        confirmed = False
        if report is not None:
            try:
                self.codec.assert_matches(
                    REPORT,
                    report["xml"],
                    self.codec.report(payment_id, report["created_at"], accepted=True),
                )
                confirmed = True
            except InvalidMx:
                confirmed = False
        matched = (
            confirmed
            and entries == expected_entries
            and placements == expected_placements
        )
        db.execute(
            "UPDATE payments SET reconciliation = %s WHERE payment_id = %s",
            ("MATCHED" if matched else "EXCEPTION", payment_id),
        )
        transition(
            db,
            payment,
            Status(payment["status"]),
            utc_text(now),
            reason=payment["reason_code"] if matched else "RECONCILIATION_DIFFERENCE",
            stage="Сверка",
        )
