package com.bbagent.agent.step.contract;

import com.fasterxml.jackson.annotation.JsonValue;

import java.util.Arrays;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import java.util.stream.Collectors;

public enum ErrorCode {
    MALFORMED_JSON("malformed_json", false),
    UNSUPPORTED_SCHEMA_VERSION("unsupported_schema_version", false),
    UNKNOWN_FIELD("unknown_field", false),
    INVALID_ALLOWED_ACTION("invalid_allowed_action", false),
    VALIDATION_ERROR("validation_error", false),
    AUTH_MISSING_CREDENTIALS("auth_missing_credentials", false),
    AUTH_INVALID_CREDENTIALS("auth_invalid_credentials", false),
    AUTH_FORBIDDEN("auth_forbidden", false),
    INVALID_MODEL_OUTPUT("invalid_model_output", true),
    MODEL_UNAVAILABLE("model_unavailable", true),
    MODEL_TIMEOUT("model_timeout", true),
    INTERNAL_ERROR("internal_error", false);

    private static final Map<String, ErrorCode> BY_VALUE = Arrays.stream(values())
            .collect(Collectors.toUnmodifiableMap(ErrorCode::getValue, Function.identity()));

    private final String value;
    private final boolean retryable;

    ErrorCode(String value, boolean retryable) {
        this.value = value;
        this.retryable = retryable;
    }

    @JsonValue
    public String getValue() {
        return value;
    }

    public boolean isRetryable() {
        return retryable;
    }

    public static Optional<ErrorCode> findByValue(String rawValue) {
        if (rawValue == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(BY_VALUE.get(rawValue));
    }
}
