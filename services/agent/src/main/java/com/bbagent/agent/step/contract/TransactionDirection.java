package com.bbagent.agent.step.contract;

import com.fasterxml.jackson.annotation.JsonValue;

import java.util.Arrays;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import java.util.stream.Collectors;

public enum TransactionDirection {
    DEBIT("debit"),
    CREDIT("credit");

    private static final Map<String, TransactionDirection> BY_VALUE = Arrays.stream(values())
            .collect(Collectors.toUnmodifiableMap(TransactionDirection::getValue, Function.identity()));

    private final String value;

    TransactionDirection(String value) {
        this.value = value;
    }

    @JsonValue
    public String getValue() {
        return value;
    }

    public static Optional<TransactionDirection> findByValue(String rawValue) {
        if (rawValue == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(BY_VALUE.get(rawValue));
    }
}
