import json
from uuid import uuid4

import psycopg

from .domain import REASONS, STAGES, TRANSITIONS, Status, money_text
from .storage import encode, owned_account, payment_data


def transition(
    db: psycopg.Connection[dict],
    payment: dict,
    status: Status,
    at: str,
    *,
    reason: str | None = None,
    stage: str | None = None,
) -> None:
    version = payment["state_version"] + 1
    if version != 1 and status not in TRANSITIONS.get(Status(payment["status"]), set()):
        raise RuntimeError(
            f"Forbidden payment transition {payment['status']} → {status}"
        )
    previous = db.execute(
        "SELECT envelope FROM payment_events WHERE payment_id = %s AND state_version = %s",
        (payment["payment_id"], version - 1),
    ).fetchone()
    db.execute(
        """UPDATE payments SET status = %s, state_version = %s, reason_code = %s
           WHERE payment_id = %s""",
        (status, version, reason, payment["payment_id"]),
    )
    row = db.execute(
        "SELECT * FROM payments WHERE payment_id = %s", (payment["payment_id"],)
    ).fetchone()
    default_stage, label, next_step = STAGES[status]
    data = payment_data(row)
    account = owned_account(db, row["client_id"], data.payer.iban)
    event = {
        "event_id": uuid4().hex,
        "type": "BankResult",
        "schema_version": 1,
        "run_id": row["trace_id"],
        "trace_id": row["trace_id"],
        "causation_id": json.loads(previous["envelope"])["event_id"]
        if previous
        else row["trace_id"],
        "timestamp": at,
        "payload": {
            "operation": "PaymentStatus",
            "status": status,
            "display_status": label,
            "stage": stage or default_stage,
            "reason_code": reason,
            "reason": REASONS.get(reason),
            "next_step": "Передайте платёж на сверку."
            if row["reconciliation"] == "EXCEPTION"
            else next_step,
            "payment_id": row["payment_id"],
            "document_id": row["document_id"],
            "draft_version": row["draft_version"],
            "state_version": version,
            "document_date": row["document_date"],
            "signed_at": row["signed_at"],
            "bank_accepted_at": row["accepted_at"],
            "settled_at": row["settled_at"],
            "credited_at": row["credited_at"],
            "returned_at": row["returned_at"],
            "reconciliation": row["reconciliation"],
            "amount": money_text(data.amount_minor),
            "currency": "BYN",
            "account_balance_after": money_text(account["balance_minor"]),
        },
    }
    db.execute(
        "INSERT INTO payment_events(payment_id, state_version, envelope) VALUES (%s, %s, %s)",
        (row["payment_id"], version, encode(event)),
    )


def events_after(db: psycopg.Connection[dict], payment_id: str, after: int) -> list[dict]:
    rows = db.execute(
        """SELECT envelope FROM payment_events WHERE payment_id = %s AND state_version > %s
           ORDER BY state_version LIMIT %s""",
        (payment_id, after, 100),
    ).fetchall()
    return [json.loads(row["envelope"]) for row in rows]
