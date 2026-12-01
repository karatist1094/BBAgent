from pydantic import BaseModel, ConfigDict, Field, model_validator


class SearchRulesRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    command_id: str | None = None
    correlation_id: str | None = None
    run_id: str | None = None
    trace_id: str | None = None
    query: str = Field(default="", max_length=2000)
    rule_id: str | None = Field(default=None, max_length=32)
    version: str | None = Field(default=None, max_length=32)
    limit: int = Field(default=3, ge=1, le=3)

    @model_validator(mode="after")
    def require_query_or_id(self):
        if not self.query.strip() and not self.rule_id:
            raise ValueError("query or rule_id is required")
        return self


class RuleFragment(BaseModel):
    rule_id: str
    version: str
    title: str
    severity: str
    explanation: str
    source_ref: str
    source_version: str
    relevance: float | None = None


class SearchRulesResponse(BaseModel):
    event_type: str = "RulesFound"
    schema_version: str = "1.0"
    command_id: str | None = None
    correlation_id: str | None = None
    run_id: str | None = None
    trace_id: str | None = None
    rules: list[RuleFragment]
    reason: str | None = None
