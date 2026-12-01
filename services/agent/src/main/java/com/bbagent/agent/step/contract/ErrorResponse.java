package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.ErrorResponseDeserializer;
import com.fasterxml.jackson.annotation.JsonProperty;
import tools.jackson.databind.annotation.JsonDeserialize;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.ToString;

import java.util.List;

@Getter
@Builder
@AllArgsConstructor
@EqualsAndHashCode
@ToString
@JsonDeserialize(using = ErrorResponseDeserializer.class)
public final class ErrorResponse {

    @NotBlank(message = "must not be blank")
    @JsonProperty("code")
    private final String code;

    @NotBlank(message = "must not be blank")
    @JsonProperty("message")
    private final String message;

    @NotBlank(message = "must not be blank")
    @JsonProperty("trace_id")
    private final String traceId;

    @JsonProperty("step_id")
    private final String stepId;

    @NotNull(message = "must not be null")
    @JsonProperty("retryable")
    private final Boolean retryable;

    @NotNull(message = "must not be null")
    @Builder.Default
    @JsonProperty("details")
    private final List<@NotNull(message = "must not be null") @Valid ErrorDetail> details = List.of();

    public static ErrorResponse of(ErrorCode errorCode, String message, String traceId, String stepId) {
        return of(errorCode, message, traceId, stepId, List.of());
    }

    public static ErrorResponse of(
            ErrorCode errorCode, String message, String traceId, String stepId, List<ErrorDetail> details) {
        return ErrorResponse.builder()
                .code(errorCode.getValue())
                .message(message)
                .traceId(traceId)
                .stepId(stepId)
                .retryable(errorCode.isRetryable())
                .details(details == null ? List.of() : List.copyOf(details))
                .build();
    }
}
