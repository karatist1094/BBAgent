from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class SearchRulesRequest(BaseModel):
    """HTTP request model for rule search."""

    model_config = ConfigDict(extra="ignore")

    command_id: str | None = None
    correlation_id: str | None = None
    run_id: str | None = None
    trace_id: str | None = None
    query: str = Field(default="", max_length=2000)
    rule_id: str | None = Field(default=None, max_length=32)
    version: str | None = Field(default=None, max_length=32)
    rule_version: str | None = Field(default=None, max_length=32)
    limit: int = Field(default=3, ge=1, le=3)

    @field_validator("rule_id", "version", "rule_version", mode="before")
    @classmethod
    def normalize_optional_str(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return _strip_optional(value)
        return value

    @model_validator(mode="after")
    def require_query_or_id(self) -> "SearchRulesRequest":
        if not self.query.strip() and not self.rule_id:
            raise ValueError("query or rule_id is required")
        return self

    @property
    def requested_version(self) -> str | None:
        return self.version or self.rule_version


class RuleFragment(BaseModel):
    """Rule fragment returned by the HTTP search endpoint."""

    rule_id: str
    version: str
    title: str
    severity: str
    explanation: str
    source_ref: str
    source_version: str
    relevance: float | None = None


class SearchRulesResponse(BaseModel):
    """HTTP response model for rule search."""

    event_type: str = "RulesFound"
    schema_version: str = "1.0"
    command_id: str | None = None
    correlation_id: str | None = None
    run_id: str | None = None
    trace_id: str | None = None
    rules: list[RuleFragment]
    reason: str | None = None


class SearchRulesKafkaPayload(BaseModel):
    """Payload of a SearchRules command on Kafka topic knowledge.commands."""

    model_config = ConfigDict(extra="forbid")

    command_id: str = Field(min_length=1)
    query: str = Field(min_length=1, max_length=500)
    rule_id: str | None = Field(default=None, max_length=32)
    rule_version: str | None = Field(default=None, max_length=32)

    @field_validator("command_id", "query", "rule_id", "rule_version")
    @classmethod
    def require_non_whitespace(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("value must contain non-whitespace characters")
        return value


class SearchRulesKafkaEnvelope(BaseModel):
    """BBAgent Kafka v1 envelope for knowledge.commands."""

    model_config = ConfigDict(extra="ignore")

    event_id: str = Field(min_length=1)
    type: Literal["SearchRules"]
    schema_version: Literal[1]
    run_id: str = Field(min_length=1)
    trace_id: str = Field(min_length=1)
    causation_id: str | None = Field(default=None, min_length=1)
    timestamp: datetime
    payload: SearchRulesKafkaPayload

    def to_search_request(self) -> SearchRulesRequest:
        return SearchRulesRequest(
            command_id=self.payload.command_id,
            run_id=self.run_id,
            trace_id=self.trace_id,
            query=self.payload.query,
            rule_id=self.payload.rule_id,
            version=self.payload.rule_version,
            limit=3,
        )


class KafkaRuleItem(BaseModel):
    """Rule item serialized inside RulesFound Kafka events."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    title: str = Field(min_length=1)
    excerpt: str = Field(min_length=1)
    source: str = Field(min_length=1)


class RulesFoundKafkaPayload(BaseModel):
    """Payload of a RulesFound event on Kafka topic knowledge.events."""

    model_config = ConfigDict(extra="forbid")

    command_id: str = Field(min_length=1)
    status: Literal["FOUND", "EMPTY"]
    rules: list[KafkaRuleItem]
    empty_reason: str | None = None

    @model_validator(mode="after")
    def validate_status_consistency(self) -> "RulesFoundKafkaPayload":
        if self.status == "FOUND":
            if not (1 <= len(self.rules) <= 3):
                raise ValueError("FOUND status requires between 1 and 3 rules")
            if self.empty_reason is not None:
                raise ValueError("FOUND status requires empty_reason to be null")
        else:
            if self.rules:
                raise ValueError("EMPTY status requires an empty rules list")
            if not self.empty_reason or not self.empty_reason.strip():
                raise ValueError("EMPTY status requires a non-empty empty_reason")
        return self


class RulesFoundKafkaEnvelope(BaseModel):
    """BBAgent Kafka v1 envelope for knowledge.events."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1)
    type: Literal["RulesFound"] = "RulesFound"
    schema_version: Literal[1] = 1
    run_id: str = Field(min_length=1)
    trace_id: str = Field(min_length=1)
    causation_id: str | None = Field(default=None, min_length=1)
    timestamp: str = Field(min_length=1)
    payload: RulesFoundKafkaPayload
