package com.bbagent.agent.step.contract;

import com.fasterxml.jackson.annotation.JsonValue;

import java.util.Arrays;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import java.util.stream.Collectors;

public enum BankReadOperation {
    LIST_ACCOUNTS("list_accounts"),
    GET_BALANCE("get_balance"),
    FIND_COUNTERPARTY("find_counterparty"),
    GET_TRANSACTIONS("get_transactions"),
    GET_PAYMENT_STATUS("get_payment_status"),
    CALCULATE_FORECAST("calculate_forecast");

    private static final Map<String, BankReadOperation> BY_VALUE = Arrays.stream(values())
            .collect(Collectors.toUnmodifiableMap(BankReadOperation::getValue, Function.identity()));

    private final String value;

    BankReadOperation(String value) {
        this.value = value;
    }

    @JsonValue
    public String getValue() {
        return value;
    }

    public static Optional<BankReadOperation> findByValue(String rawValue) {
        if (rawValue == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(BY_VALUE.get(rawValue));
    }
}
