package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.StepResponseDeserializer;
import com.bbagent.agent.step.contract.validation.ConsistentActionArguments;
import com.bbagent.agent.step.contract.validation.UniqueStrings;
import com.fasterxml.jackson.annotation.JsonProperty;
import tools.jackson.databind.annotation.JsonDeserialize;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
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
@ConsistentActionArguments
@JsonDeserialize(using = StepResponseDeserializer.class)
public final class StepResponse {

    @NotBlank(message = "must not be blank")
    @Size(max = 128, message = "length must be at most 128")
    @JsonProperty("step_id")
    private final String stepId;

    @NotNull(message = "must not be null")
    @JsonProperty("action")
    private final ActionType action;

    @NotNull(message = "must not be null")
    @Valid
    @JsonProperty("arguments")
    private final ActionArguments arguments;

    @NotNull(message = "must not be null")
    @UniqueStrings(message = "evidence must not contain duplicate observation ids")
    @JsonProperty("evidence")
    private final List<@NotBlank(message = "must not be blank") String> evidence;
}
