from __future__ import annotations

from pathlib import Path

import pytest

from mx_projection import Projection, status_update


def _mx_event(event_id: str, status: str, state_version: int) -> dict:
    return {
        "event_id": event_id,
        "type": "BankResult",
        "schema_version": 1,
        "run_id": "run-mx-1",
        "trace_id": "trace-mx-1",
        "causation_id": "cmd-mx-1",
        "timestamp": "2026-12-01T12:00:00+03:00",
        "payload": {
            "operation": "PaymentStatus",
            "status": status,
            "display_status": status,
            "payment_id": "pay-mx-1",
            "draft_version": 1,
            "state_version": state_version,
            "amount": "1500.00",
            "currency": "BYN",
            "account_balance_after": "1500.00",
        },
    }


def test_mx_status_update_maps_states_and_ignores_non_mx() -> None:
    assert status_update({"type": "Other", "payload": {}}) is None
    assert status_update({"type": "BankResult", "payload": {"operation": "Balance"}}) is None

    accepted = status_update(_mx_event("e1", "ACCEPTED_BY_BANK", 1))
    assert accepted is not None
    assert accepted["type"] == "RunUpdated"
    assert accepted["payload"]["state"] == "PROCESSING"
    assert accepted["payload"]["payment_status"]["kind"] == "payment_status"

    credited = status_update(_mx_event("e2", "CREDITED", 2))
    assert credited is not None
    assert credited["payload"]["state"] == "COMPLETED"


def test_mx_status_update_rejects_invalid_payload() -> None:
    bad = _mx_event("e-bad", "UNKNOWN_STATE", 1)
    with pytest.raises(ValueError):
        status_update(bad)


def test_mx_projection_monotonic_version_and_outbox(tmp_path: Path) -> None:
    proj = Projection(tmp_path / "mx.sqlite3")
    assert proj.save(_mx_event("e2", "CREDITED", 2)) is True
    # Older state_version is rejected
    assert proj.save(_mx_event("e1", "ACCEPTED_BY_BANK", 1)) is False

    pending = proj.pending()
    assert len(pending) == 1
    event_id, run_id, _env = pending[0]
    assert run_id == "run-mx-1"
    proj.acknowledge(event_id)
    assert proj.pending() == []
