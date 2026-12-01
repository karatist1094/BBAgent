package com.bbagent.agent.step.application.port;

import java.util.List;
import java.util.Objects;

public class LlmInvalidResponseException extends LlmException {

    private final List<Violation> details;

    public LlmInvalidResponseException(String message) {
        this(message, List.of(), null);
    }

    public LlmInvalidResponseException(String message, Throwable cause) {
        this(message, List.of(), cause);
    }

    public LlmInvalidResponseException(String message, String field, String reason) {
        this(message, List.of(new Violation(field, reason)), null);
    }

    public LlmInvalidResponseException(String message, List<Violation> details) {
        this(message, details, null);
    }

    public LlmInvalidResponseException(String message, List<Violation> details, Throwable cause) {
        super(message, cause);
        this.details = details == null ? List.of() : List.copyOf(details);
    }

    public List<Violation> getDetails() {
        return details;
    }

    public record Violation(String field, String reason) {

        public Violation {
            Objects.requireNonNull(field, "field must not be null");
            Objects.requireNonNull(reason, "reason must not be null");
            if (field.isBlank()) {
                throw new IllegalArgumentException("field must not be blank");
            }
            if (reason.isBlank()) {
                throw new IllegalArgumentException("reason must not be blank");
            }
        }
    }
}
