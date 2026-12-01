from __future__ import annotations

import json
from typing import Any

import httpx
from conftest import validate_agent_request, validate_kafka_topic

from coordinator_app.models import OutboxEvent, RunRecord, StepRecord
from coordinator_app.orchestrator import process_incoming_event
from coordinator_app.runner import fetch_pending_outbox, handle_kafka_batch, mark_outbox_published
from coordinator_app.schemas import make_envelope
from coordinator_app.tasks import execute_step


def _drain_outbox(session_factory) -> list[tuple[str, dict[str, Any]]]:
    items = fetch_pending_outbox(session_factory, 100)
    published: list[tuple[str, dict[str, Any]]] = []
    for outbox_id, _eid, topic, _key, payload_json in items:
        published.append((topic, json.loads(payload_json)))
        mark_outbox_published(session_factory, outbox_id)
    return published


def test_s1_balance_end_to_end(session_factory, settings) -> None:
    agent_calls: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Service-Token"] == "secret-service-token"
        body = json.loads(request.content)
        validate_agent_request(body)
        agent_calls.append(body)
        if len(agent_calls) == 1:
            assert body["observations"] == []
            assert "cancel_draft" not in body["allowed_actions"]
            return httpx.Response(
                200,
                json={
                    "step_id": body["step_id"],
                    "action": "bank_read",
                    "arguments": {"operation": "list_accounts", "filters": {}},
                    "evidence": [],
                },
            )
        assert len(body["observations"]) == 1
        obs = body["observations"][0]
        assert obs["kind"] == "accounts"
        assert obs["accounts"][0]["balance"] == "3000.00"
        return httpx.Response(
            200,
            json={
                "step_id": body["step_id"],
                "action": "answer",
                "arguments": {
                    "text": "На счёте acc_byn_01 доступно 3000.00 BYN.",
                    "sources": [obs["id"], "acc_byn_01"],
                },
                "evidence": [obs["id"]],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))

    # 1. ChatSubmitted arrives on ui.commands
    chat_evt = make_envelope(
        event_id="evt-chat-s1",
        event_type="ChatSubmitted",
        run_id="run-s1",
        trace_id="trace-s1",
        payload={
            "command_id": "cmd-chat-s1",
            "owner_id": "user-1",
            "message": "Сколько у меня сейчас денег?",
        },
    )
    assert handle_kafka_batch(session_factory, settings, [("ui.commands", json.dumps(chat_evt).encode())]) == 1

    outbox_1 = _drain_outbox(session_factory)
    assert len(outbox_1) == 1
    assert outbox_1[0][0] == "ui.events"
    validate_kafka_topic("ui.events", outbox_1[0][1])
    assert outbox_1[0][1]["payload"]["state"] == "RUNNING"

    # 2. Celery worker executes step 1
    res1 = execute_step("run-s1-s1", session_factory=session_factory, settings=settings, http_client=client)
    assert res1["status"] == "decided"
    outbox_2 = _drain_outbox(session_factory)
    assert len(outbox_2) == 1
    topic, agent_dec_evt = outbox_2[0]
    assert topic == "agent.events"
    validate_kafka_topic("agent.events", agent_dec_evt)

    # 3. Orchestrator consumes AgentDecision -> emits Balance to bank.commands
    handle_kafka_batch(session_factory, settings, [("agent.events", json.dumps(agent_dec_evt).encode())])
    outbox_3 = _drain_outbox(session_factory)
    assert len(outbox_3) == 1
    topic, bank_cmd_evt = outbox_3[0]
    assert topic == "bank.commands"
    validate_kafka_topic("bank.commands", bank_cmd_evt)
    assert bank_cmd_evt["type"] == "Balance"
    assert bank_cmd_evt["payload"]["owner_id"] == "user-1"

    # 4. Bank returns Balance BankResult -> orchestrator creates step 2
    bank_res_evt = make_envelope(
        event_id="evt-bank-s1",
        event_type="BankResult",
        run_id="run-s1",
        trace_id="trace-s1",
        causation_id=bank_cmd_evt["payload"]["command_id"],
        payload={
            "command_id": bank_cmd_evt["payload"]["command_id"],
            "operation": "Balance",
            "status": "OK",
            "accounts": [
                {
                    "account_id": "acc_byn_01",
                    "currency": "BYN",
                    "balance": "3000.00",
                    "available": "3000.00",
                }
            ],
        },
    )
    handle_kafka_batch(session_factory, settings, [("bank.events", json.dumps(bank_res_evt).encode())])

    # 5. Celery worker executes step 2 -> answer
    res2 = execute_step("run-s1-s2", session_factory=session_factory, settings=settings, http_client=client)
    assert res2["action"] == "answer"
    outbox_4 = _drain_outbox(session_factory)
    assert outbox_4[0][0] == "agent.events"
    handle_kafka_batch(session_factory, settings, [("agent.events", json.dumps(outbox_4[0][1]).encode())])

    outbox_5 = _drain_outbox(session_factory)
    assert len(outbox_5) == 1
    assert outbox_5[0][0] == "ui.events"
    validate_kafka_topic("ui.events", outbox_5[0][1])
    assert outbox_5[0][1]["payload"]["state"] == "COMPLETED"
    assert "3000.00 BYN" in outbox_5[0][1]["payload"]["message"]


def test_s4_draft_approval_and_mx_status_flow(session_factory, settings) -> None:
    step_answers = [
        {
            "action": "bank_read",
            "arguments": {"operation": "find_counterparty", "filters": {"query": "ООО Ромашка"}},
            "evidence": [],
        },
        {
            "action": "draft",
            "arguments": {
                "account_id": "acc_byn_01",
                "counterparty_id": "cp_romashka_01",
                "amount": "1500.00",
                "currency": "BYN",
                "purpose": "Оплата по счёту за услуги",
            },
            "evidence_idx": 0,
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        validate_agent_request(body)
        idx = len(body["observations"])
        spec = step_answers[idx]
        evidence = [body["observations"][spec["evidence_idx"]]["id"]] if "evidence_idx" in spec else []
        return httpx.Response(
            200,
            json={
                "step_id": body["step_id"],
                "action": spec["action"],
                "arguments": spec["arguments"],
                "evidence": evidence,
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))

    chat_evt = make_envelope(
        event_id="evt-chat-s4",
        event_type="ChatSubmitted",
        run_id="run-s4",
        trace_id="trace-s4",
        payload={
            "command_id": "cmd-chat-s4",
            "owner_id": "user-1",
            "message": "Оплати счёт ООО Ромашка на 1500 BYN за услуги",
        },
    )
    handle_kafka_batch(session_factory, settings, [("ui.commands", json.dumps(chat_evt).encode())])
    _drain_outbox(session_factory)

    # Step 1: find_counterparty
    execute_step("run-s4-s1", session_factory=session_factory, settings=settings, http_client=client)
    _, dec1 = _drain_outbox(session_factory)[0]
    handle_kafka_batch(session_factory, settings, [("agent.events", json.dumps(dec1).encode())])
    _, find_cp_cmd = _drain_outbox(session_factory)[0]
    validate_kafka_topic("bank.commands", find_cp_cmd)

    cp_res = make_envelope(
        event_id="evt-cp-s4",
        event_type="BankResult",
        run_id="run-s4",
        trace_id="trace-s4",
        causation_id=find_cp_cmd["payload"]["command_id"],
        payload={
            "command_id": find_cp_cmd["payload"]["command_id"],
            "operation": "FindCounterparty",
            "status": "OK",
            "candidates": [{"id": "cp_romashka_01", "name": "ООО Ромашка"}],
        },
    )
    handle_kafka_batch(session_factory, settings, [("bank.events", json.dumps(cp_res).encode())])

    # Step 2: create draft
    execute_step("run-s4-s2", session_factory=session_factory, settings=settings, http_client=client)
    _, dec2 = _drain_outbox(session_factory)[0]
    handle_kafka_batch(session_factory, settings, [("agent.events", json.dumps(dec2).encode())])
    _, draft_cmd = _drain_outbox(session_factory)[0]
    validate_kafka_topic("bank.commands", draft_cmd)
    assert draft_cmd["type"] == "CreateDraft"

    draft_res = make_envelope(
        event_id="evt-draft-s4",
        event_type="BankResult",
        run_id="run-s4",
        trace_id="trace-s4",
        causation_id=draft_cmd["payload"]["command_id"],
        payload={
            "command_id": draft_cmd["payload"]["command_id"],
            "operation": "CreateDraft",
            "status": "AWAITING_CONFIRMATION",
            "payment_id": "pay-s4-1",
            "draft_version": 1,
            "recipient": "ООО Ромашка",
            "account_id": "acc_byn_01",
            "amount": "1500.00",
            "currency": "BYN",
            "purpose": "Оплата по счёту за услуги",
            "fee": "0.00",
        },
    )
    handle_kafka_batch(session_factory, settings, [("bank.events", json.dumps(draft_res).encode())])
    ui_evts = _drain_outbox(session_factory)
    assert len(ui_evts) == 1
    validate_kafka_topic("ui.events", ui_evts[0][1])
    assert ui_evts[0][1]["payload"]["state"] == "WAITING_CONFIRMATION"
    assert ui_evts[0][1]["payload"]["card"]["total"] == "1500.00"

    # Duplicate PaymentApproved must not dispatch any bank command
    for idx in (1, 2):
        approved_evt = make_envelope(
            event_id=f"evt-approved-{idx}",
            event_type="PaymentApproved",
            run_id="run-s4",
            trace_id="trace-s4",
            payload={
                "command_id": f"cmd-app-{idx}",
                "payment_id": "pay-s4-1",
                "draft_version": 1,
                "decision_id": "dec-s4-1",
            },
        )
        handle_kafka_batch(session_factory, settings, [("ui.commands", json.dumps(approved_evt).encode())])

    post_approve_outbox = _drain_outbox(session_factory)
    assert all(topic != "bank.commands" for topic, _ in post_approve_outbox)

    # Async MX status update: ACCEPTED_BY_BANK (v1) then CREDITED (v2)
    mx_v1 = make_envelope(
        event_id="evt-mx-1",
        event_type="BankResult",
        run_id="run-s4",
        trace_id="trace-s4",
        payload={
            "operation": "PaymentStatus",
            "status": "ACCEPTED_BY_BANK",
            "display_status": "Принят банком",
            "payment_id": "pay-s4-1",
            "draft_version": 1,
            "state_version": 1,
            "amount": "1500.00",
            "currency": "BYN",
            "account_balance_after": "1500.00",
        },
    )
    mx_v2 = make_envelope(
        event_id="evt-mx-2",
        event_type="BankResult",
        run_id="run-s4",
        trace_id="trace-s4",
        payload={
            "operation": "PaymentStatus",
            "status": "CREDITED",
            "display_status": "Зачислен",
            "payment_id": "pay-s4-1",
            "draft_version": 1,
            "state_version": 2,
            "amount": "1500.00",
            "currency": "BYN",
            "account_balance_after": "1500.00",
        },
    )
    # Deliver v2 first, then stale v1 -> only v2 must apply
    handle_kafka_batch(session_factory, settings, [("bank.events", json.dumps(mx_v2).encode())])
    handle_kafka_batch(session_factory, settings, [("bank.events", json.dumps(mx_v1).encode())])
    mx_outbox = _drain_outbox(session_factory)
    assert len(mx_outbox) == 1
    assert mx_outbox[0][0] == "ui.events"
    payload = mx_outbox[0][1]["payload"]
    assert payload["state"] == "COMPLETED"
    assert payload["bank_result"]["status"] == "CREDITED"
    assert payload["payment_status"]["kind"] == "payment_status"
    assert payload["payment_status"]["account_balance_after"] == "1500.00"


def test_s7_policy_refusal_and_rules_found_and_clarify_resume(session_factory, settings) -> None:
    with session_factory() as session, session.begin():
        # Step 1: ChatSubmitted -> clarify
        process_incoming_event(
            session,
            "ui.commands",
            make_envelope(
                event_id="evt-c1",
                event_type="ChatSubmitted",
                run_id="run-s7",
                trace_id="trace-s7",
                payload={"command_id": "c1", "owner_id": "u1", "message": "Оплати Ромашке 1500"},
            ),
            settings,
        )
        process_incoming_event(
            session,
            "agent.events",
            make_envelope(
                event_id="evt-a1",
                event_type="AgentDecision",
                run_id="run-s7",
                trace_id="trace-s7",
                payload={
                    "step_id": "run-s7-s1",
                    "action": "clarify",
                    "arguments": {"question": "Подтвердите назначение платежа."},
                    "evidence": [],
                },
            ),
            settings,
        )
        run = session.get(RunRecord, "run-s7")
        assert run is not None and run.state == "WAITING_CLARIFICATION"

        # Resume after clarify
        process_incoming_event(
            session,
            "ui.commands",
            make_envelope(
                event_id="evt-c2",
                event_type="ChatSubmitted",
                run_id="run-s7",
                trace_id="trace-s7",
                payload={"command_id": "c2", "owner_id": "u1", "message": "За услуги"},
            ),
            settings,
        )
        assert run.state == "RUNNING"
        assert run.current_step_id == "run-s7-s2"

        # Step 2: draft -> CreateDraft rejected POL-003 -> search_rules -> RulesFound -> answer
        process_incoming_event(
            session,
            "agent.events",
            make_envelope(
                event_id="evt-a2",
                event_type="AgentDecision",
                run_id="run-s7",
                trace_id="trace-s7",
                payload={
                    "step_id": "run-s7-s2",
                    "action": "draft",
                    "arguments": {
                        "account_id": "acc_byn_01",
                        "counterparty_id": "cp_romashka_01",
                        "amount": "1500.00",
                        "currency": "BYN",
                        "purpose": "За услуги",
                    },
                    "evidence": [],
                },
            ),
            settings,
        )
        process_incoming_event(
            session,
            "bank.events",
            make_envelope(
                event_id="evt-b-rej",
                event_type="BankResult",
                run_id="run-s7",
                trace_id="trace-s7",
                payload={
                    "command_id": "cmd-run-s7-s2",
                    "operation": "CreateDraft",
                    "status": "REJECTED",
                    "account_id": "acc_byn_01",
                    "counterparty_id": "cp_romashka_01",
                    "requested_amount": "1500.00",
                    "available_amount": "800.00",
                    "deficit_amount": "700.00",
                    "currency": "BYN",
                    "rejection_reasons": [
                        {
                            "rule_id": "POL-003",
                            "rule_version": "v1",
                            "severity": "block",
                            "reason": "Недостаточно средств",
                        }
                    ],
                },
            ),
            settings,
        )
        assert run.current_step_id == "run-s7-s3"

        process_incoming_event(
            session,
            "agent.events",
            make_envelope(
                event_id="evt-a3",
                event_type="AgentDecision",
                run_id="run-s7",
                trace_id="trace-s7",
                payload={
                    "step_id": "run-s7-s3",
                    "action": "search_rules",
                    "arguments": {"query": "POL-003", "rule_id": "POL-003", "rule_version": "v1"},
                    "evidence": [],
                },
            ),
            settings,
        )
        # Verify legacy flat knowledge response is also accepted cleanly
        process_incoming_event(
            session,
            "knowledge.events",
            {
                "event_id": "evt-k1",
                "event_type": "RulesFound",
                "schema_version": "1.0",
                "command_id": "cmd-run-s7-s3",
                "run_id": "run-s7",
                "trace_id": "trace-s7",
                "rules": [
                    {
                        "rule_id": "POL-003",
                        "version": "v1",
                        "title": "Достаточность средств",
                        "severity": "block",
                        "explanation": "Блокировка при нехватке средств.",
                        "source_ref": "Регламент СДБО §3.3",
                        "source_version": "1",
                    }
                ],
            },
            settings,
        )
        step4 = session.get(StepRecord, "run-s7-s4")
        assert step4 is not None
        req4 = json.loads(step4.request_json)
        validate_agent_request(req4)
        kinds = [obs["kind"] for obs in req4["observations"]]
        assert kinds == ["policy_refusal", "rules_found"]
        assert req4["observations"][1]["rules"][0]["excerpt"] == "Блокировка при нехватке средств."


def test_max_steps_limit_enforced(session_factory, settings) -> None:
    settings_2 = settings.model_copy(update={"max_steps_per_run": 2})
    with session_factory() as session, session.begin():
        process_incoming_event(
            session,
            "ui.commands",
            make_envelope(
                event_id="e-chat",
                event_type="ChatSubmitted",
                run_id="run-limit",
                trace_id="trace-limit",
                payload={"command_id": "c-1", "owner_id": "u1", "message": "Баланс"},
            ),
            settings_2,
        )
        for step_num in (1, 2):
            step_id = f"run-limit-s{step_num}"
            process_incoming_event(
                session,
                "agent.events",
                make_envelope(
                    event_id=f"e-dec-{step_num}",
                    event_type="AgentDecision",
                    run_id="run-limit",
                    trace_id="trace-limit",
                    payload={
                        "step_id": step_id,
                        "action": "bank_read",
                        "arguments": {"operation": "list_accounts", "filters": {}},
                        "evidence": [],
                    },
                ),
                settings_2,
            )
            process_incoming_event(
                session,
                "bank.events",
                make_envelope(
                    event_id=f"e-bank-{step_num}",
                    event_type="BankResult",
                    run_id="run-limit",
                    trace_id="trace-limit",
                    payload={
                        "command_id": f"cmd-{step_id}",
                        "operation": "Balance",
                        "status": "OK",
                        "accounts": [],
                    },
                ),
                settings_2,
            )
        run = session.get(RunRecord, "run-limit")
        assert run is not None
        assert run.state == "FAILED"
        outbox_rows = session.query(OutboxEvent).filter(OutboxEvent.topic == "ui.events").all()
        last_ui = json.loads(outbox_rows[-1].payload_json)
        assert last_ui["payload"]["state"] == "FAILED"
        assert "лимит шагов" in last_ui["payload"]["rejection"]
