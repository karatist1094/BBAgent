package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.ErrorDetailDeserializer;
import com.fasterxml.jackson.annotation.JsonProperty;
import tools.jackson.databind.annotation.JsonDeserialize;
import jakarta.validation.constraints.NotBlank;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.ToString;

@Getter
@Builder
@AllArgsConstructor
@EqualsAndHashCode
@ToString
@JsonDeserialize(using = ErrorDetailDeserializer.class)
public final class ErrorDetail {

    @NotBlank(message = "must not be blank")
    @JsonProperty("field")
    private final String field;

    @NotBlank(message = "must not be blank")
    @JsonProperty("reason")
    private final String reason;
}
