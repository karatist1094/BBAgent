from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TRACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:/-]{1,128}$")
CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
POSITIVE_MONEY_PATTERN = re.compile(r"^(?!0+(\.0{1,2})?$)[0-9]+(\.[0-9]{1,2})?$")
NON_NEGATIVE_MONEY_PATTERN = re.compile(r"^[0-9]+(\.[0-9]{1,2})?$")
ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

ALLOWED_ACTIONS: tuple[str, ...] = (
    "bank_read",
    "draft",
    "search_rules",
    "clarify",
    "answer",
    "cancel_draft",
)

MVP_ALLOWED_ACTIONS: list[str] = [
    "bank_read",
    "search_rules",
    "draft",
    "clarify",
    "answer",
]

SECRET_KEYS: frozenset[str] = frozenset(
    {
        "otp",
        "otp_code",
        "sms_code",
        "one_time_token",
        "confirm_token",
        "confirm_token_hash",
        "bank_key",
        "bank_api_key",
        "api_key",
        "secret",
        "private_key",
        "signature",
        "pin",
        "password",
        "authorization",
    }
)


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


def scrub_secrets(value: Any) -> Any:
    """Recursively remove sensitive keys (OTP, tokens, secrets) before LLM/log use."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in SECRET_KEYS:
                continue
            cleaned[key] = scrub_secrets(item)
        return cleaned
    if isinstance(value, list):
        return [scrub_secrets(item) for item in value]
    return value


def _require_non_blank(value: str, field_name: str = "value") -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must not be blank")
    return value


class KafkaEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1)
    type: str = Field(min_length=1)
    schema_version: Literal[1]
    run_id: str = Field(min_length=1)
    trace_id: str = Field(min_length=1)
    causation_id: str | None = None
    timestamp: str = Field(min_length=1)
    payload: dict[str, Any]

    @field_validator("event_id", "type", "run_id", "trace_id", "timestamp")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        return _require_non_blank(value)


def make_envelope(
    *,
    event_type: str,
    run_id: str,
    trace_id: str,
    payload: dict[str, Any],
    causation_id: str | None = None,
    event_id: str | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    return {
        "event_id": event_id or str(uuid4()),
        "type": event_type,
        "schema_version": 1,
        "run_id": run_id,
        "trace_id": trace_id,
        "causation_id": causation_id,
        "timestamp": timestamp or utcnow_iso(),
        "payload": payload,
    }


class HistoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant", "step"]
    content: str = Field(min_length=1, max_length=4000)
    step_id: str | None = None
    action: Literal["bank_read", "draft", "search_rules", "clarify", "answer", "cancel_draft"] | None = None
    arguments: dict[str, Any] | None = None
    evidence: list[str] | None = None

    @field_validator("content")
    @classmethod
    def _non_blank_content(cls, value: str) -> str:
        return _require_non_blank(value, "content")


class StepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    run_id: str = Field(min_length=1, max_length=128)
    step_id: str = Field(min_length=1, max_length=128)
    trace_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)
    history: list[HistoryItem] = Field(default_factory=list, max_length=50)
    observations: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    allowed_actions: list[
        Literal["bank_read", "draft", "search_rules", "clarify", "answer", "cancel_draft"]
    ] = Field(min_length=1)

    @field_validator("trace_id")
    @classmethod
    def _valid_trace_id(cls, value: str) -> str:
        if not TRACE_ID_PATTERN.match(value):
            raise ValueError("Invalid trace_id format")
        return value

    @field_validator("run_id", "step_id", "message")
    @classmethod
    def _non_blank_str(cls, value: str) -> str:
        return _require_non_blank(value)


class BankReadFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str | None = None
    counterparty_id: str | None = None
    payment_id: str | None = None
    query: str | None = None
    currency: str | None = None
    target_date: str | None = None
    horizon_days: int | None = Field(default=None, ge=1, le=365)
    date_from: str | None = None
    date_to: str | None = None
    direction: Literal["debit", "credit"] | None = None
    min_amount: str | None = None
    max_amount: str | None = None
    payment_amount: str | None = None
    limit: int | None = Field(default=None, ge=1, le=100)
    cursor: str | None = None

    @field_validator("currency")
    @classmethod
    def _valid_currency(cls, value: str | None) -> str | None:
        if value is not None and not CURRENCY_PATTERN.match(value):
            raise ValueError("currency must be 3 uppercase letters")
        return value

    @field_validator("target_date", "date_from", "date_to")
    @classmethod
    def _valid_date(cls, value: str | None) -> str | None:
        if value is not None and not ISO_DATE_PATTERN.match(value):
            raise ValueError("date must be YYYY-MM-DD")
        return value

    @field_validator("min_amount", "max_amount", "payment_amount")
    @classmethod
    def _valid_amount(cls, value: str | None) -> str | None:
        if value is not None and not NON_NEGATIVE_MONEY_PATTERN.match(value):
            raise ValueError("amount must be non-negative decimal string")
        return value


class BankReadArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal[
        "list_accounts",
        "get_balance",
        "find_counterparty",
        "get_transactions",
        "get_payment_status",
        "calculate_forecast",
    ]
    filters: BankReadFilters

    @model_validator(mode="after")
    def _check_operation_filters(self) -> BankReadArguments:
        if self.operation == "find_counterparty" and (
            not self.filters.query or not self.filters.query.strip()
        ):
            raise ValueError("find_counterparty requires filters.query")
        if self.operation == "get_payment_status" and (
            not self.filters.payment_id or not self.filters.payment_id.strip()
        ):
            raise ValueError("get_payment_status requires filters.payment_id")
        if self.operation == "calculate_forecast":
            if not self.filters.currency:
                raise ValueError("calculate_forecast requires filters.currency")
            if self.filters.target_date is None and self.filters.horizon_days is None:
                raise ValueError("calculate_forecast requires target_date or horizon_days")
        return self


class DraftArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(min_length=1)
    counterparty_id: str = Field(min_length=1)
    amount: str
    currency: str
    purpose: str = Field(min_length=1, max_length=210)
    execution_date: str | None = None
    source_document_id: str | None = None
    min_balance: str | None = None
    reserve_amount: str | None = None

    @field_validator("account_id", "counterparty_id", "purpose")
    @classmethod
    def _non_blank_fields(cls, value: str) -> str:
        return _require_non_blank(value)

    @field_validator("amount")
    @classmethod
    def _valid_positive_amount(cls, value: str) -> str:
        if not POSITIVE_MONEY_PATTERN.match(value):
            raise ValueError("amount must be strictly positive decimal string")
        return value

    @field_validator("min_balance", "reserve_amount")
    @classmethod
    def _valid_min_balance(cls, value: str | None) -> str | None:
        if value is not None and not NON_NEGATIVE_MONEY_PATTERN.match(value):
            raise ValueError("min_balance must be non-negative decimal string")
        return value

    @model_validator(mode="after")
    def _normalize_reserve(self) -> DraftArguments:
        if self.min_balance is None and self.reserve_amount is not None:
            self.min_balance = self.reserve_amount
        self.reserve_amount = None
        return self

    @field_validator("currency")
    @classmethod
    def _valid_currency(cls, value: str) -> str:
        if not CURRENCY_PATTERN.match(value):
            raise ValueError("currency must be 3 uppercase letters")
        return value

    @field_validator("execution_date")
    @classmethod
    def _valid_exec_date(cls, value: str | None) -> str | None:
        if value is not None and not ISO_DATE_PATTERN.match(value):
            raise ValueError("execution_date must be YYYY-MM-DD")
        return value


class SearchRulesArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    rule_id: str | None = None
    rule_version: str | None = None

    @field_validator("query")
    @classmethod
    def _non_blank_query(cls, value: str) -> str:
        return _require_non_blank(value, "query")


class ClarifyArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=1000)
    candidate_ids: list[str] | None = None
    options: list[str] | None = None

    @field_validator("question")
    @classmethod
    def _non_blank_question(cls, value: str) -> str:
        return _require_non_blank(value, "question")


class AnswerArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4000)
    sources: list[str]
    assumptions: list[str] | None = None
    next_step: str | None = None

    @field_validator("text")
    @classmethod
    def _non_blank_text(cls, value: str) -> str:
        return _require_non_blank(value, "text")


class CancelDraftArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_id: str = Field(min_length=1)
    reason: str | None = Field(default=None, max_length=200)

    @field_validator("draft_id")
    @classmethod
    def _non_blank_draft_id(cls, value: str) -> str:
        return _require_non_blank(value, "draft_id")


_ACTION_ARG_MODELS: dict[str, type[BaseModel]] = {
    "bank_read": BankReadArguments,
    "draft": DraftArguments,
    "search_rules": SearchRulesArguments,
    "clarify": ClarifyArguments,
    "answer": AnswerArguments,
    "cancel_draft": CancelDraftArguments,
}


class StepResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(min_length=1)
    action: Literal["bank_read", "draft", "search_rules", "clarify", "answer", "cancel_draft"]
    arguments: dict[str, Any]
    evidence: list[str]

    @field_validator("evidence")
    @classmethod
    def _unique_evidence(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("evidence must not contain duplicates")
        if any(not item.strip() for item in value):
            raise ValueError("evidence IDs must not be blank")
        return value

    def validate_for_request(self, request: StepRequest) -> StepResponse:
        if self.step_id != request.step_id:
            raise ValueError("step_id mismatch in Agent response")
        if self.action not in request.allowed_actions:
            raise ValueError(f"disallowed action: {self.action}")
        obs_ids = {obs.get("id") for obs in request.observations if isinstance(obs, dict)}
        if not set(self.evidence).issubset(obs_ids):
            raise ValueError("evidence references unknown observation id")
        arg_model = _ACTION_ARG_MODELS[self.action]
        validated_args = arg_model.model_validate(self.arguments)
        return StepResponse(
            step_id=self.step_id,
            action=self.action,
            arguments=validated_args.model_dump(exclude_none=True),
            evidence=self.evidence,
        )


class AgentErrorResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = Field(min_length=1)
    message: str = ""
    trace_id: str = ""
    step_id: str | None = None
    retryable: bool = False
    details: list[dict[str, Any]] = Field(default_factory=list)
