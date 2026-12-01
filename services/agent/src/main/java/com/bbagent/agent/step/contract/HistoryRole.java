package com.bbagent.agent.step.contract;

import com.fasterxml.jackson.annotation.JsonValue;

import java.util.Arrays;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import java.util.stream.Collectors;

public enum HistoryRole {
    USER("user"),
    ASSISTANT("assistant"),
    STEP("step");

    private static final Map<String, HistoryRole> BY_VALUE = Arrays.stream(values())
            .collect(Collectors.toUnmodifiableMap(HistoryRole::getValue, Function.identity()));

    private final String value;

    HistoryRole(String value) {
        this.value = value;
    }

    @JsonValue
    public String getValue() {
        return value;
    }

    public static Optional<HistoryRole> findByValue(String rawValue) {
        if (rawValue == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(BY_VALUE.get(rawValue));
    }
}
