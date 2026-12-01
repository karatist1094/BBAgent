package com.bbagent.agent.step.contract;

import com.fasterxml.jackson.annotation.JsonValue;

import java.util.Arrays;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import java.util.stream.Collectors;

public enum ActionType {
    BANK_READ("bank_read", false, BankReadArguments.class),
    DRAFT("draft", false, DraftArguments.class),
    SEARCH_RULES("search_rules", false, SearchRulesArguments.class),
    CLARIFY("clarify", false, ClarifyArguments.class),
    ANSWER("answer", false, AnswerArguments.class),
    CANCEL_DRAFT("cancel_draft", true, CancelDraftArguments.class);

    private static final Map<String, ActionType> BY_VALUE = Arrays.stream(values())
            .collect(Collectors.toUnmodifiableMap(ActionType::getValue, Function.identity()));

    private final String value;
    private final boolean extension;
    private final Class<? extends ActionArguments> argumentsClass;

    ActionType(String value, boolean extension, Class<? extends ActionArguments> argumentsClass) {
        this.value = value;
        this.extension = extension;
        this.argumentsClass = argumentsClass;
    }

    @JsonValue
    public String getValue() {
        return value;
    }

    public boolean isExtension() {
        return extension;
    }

    public Class<? extends ActionArguments> getArgumentsClass() {
        return argumentsClass;
    }

    public boolean matches(ActionArguments arguments) {
        return argumentsClass.isInstance(arguments);
    }

    public static Optional<ActionType> findByValue(String rawValue) {
        if (rawValue == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(BY_VALUE.get(rawValue));
    }
}
