package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.StepRequestDeserializer;
import com.bbagent.agent.step.contract.validation.AllowedAction;
import com.bbagent.agent.step.contract.validation.SupportedSchemaVersion;
import com.bbagent.agent.step.contract.validation.UniqueObservationIds;
import com.bbagent.agent.step.contract.validation.UniqueStrings;
import com.bbagent.agent.step.contract.validation.ValidTraceId;
import com.fasterxml.jackson.annotation.JsonIgnore;
import com.fasterxml.jackson.annotation.JsonProperty;
import tools.jackson.databind.annotation.JsonDeserialize;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.ToString;

import java.util.LinkedHashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;

@Getter
@Builder
@AllArgsConstructor
@EqualsAndHashCode
@ToString
@JsonDeserialize(using = StepRequestDeserializer.class)
public final class StepRequest {

    @NotNull(message = "must not be null")
    @SupportedSchemaVersion
    @JsonProperty("schema_version")
    private final Integer schemaVersion;

    @NotBlank(message = "must not be blank")
    @Size(max = 128, message = "length must be at most 128")
    @JsonProperty("run_id")
    private final String runId;

    @NotBlank(message = "must not be blank")
    @Size(max = 128, message = "length must be at most 128")
    @JsonProperty("step_id")
    private final String stepId;

    @NotNull(message = "must not be null")
    @ValidTraceId
    @JsonProperty("trace_id")
    private final String traceId;

    @NotBlank(message = "must not be blank")
    @Size(max = 4000, message = "length must be at most 4000")
    @JsonProperty("message")
    private final String message;

    @NotNull(message = "must not be null")
    @Size(max = 50, message = "must contain at most 50 items")
    @JsonProperty("history")
    private final List<@NotNull(message = "must not be null") @Valid HistoryItem> history;

    @NotNull(message = "must not be null")
    @Size(max = 20, message = "must contain at most 20 items")
    @UniqueObservationIds
    @JsonProperty("observations")
    private final List<@NotNull(message = "must not be null") @Valid Observation> observations;

    @NotNull(message = "must not be null")
    @NotEmpty(message = "must contain at least one allowed action")
    @Size(max = 6, message = "must contain at most 6 allowed actions")
    @UniqueStrings(message = "allowed_actions must not contain duplicate values")
    @JsonProperty("allowed_actions")
    private final List<@NotNull(message = "must not be null") @AllowedAction String> allowedActions;

    @JsonIgnore
    public boolean isActionAllowed(ActionType actionType) {
        return actionType != null && allowedActions != null && allowedActions.contains(actionType.getValue());
    }

    @JsonIgnore
    public List<ActionType> allowedActionTypes() {
        if (allowedActions == null) {
            return List.of();
        }
        return allowedActions.stream()
                .map(ActionType::findByValue)
                .flatMap(Optional::stream)
                .toList();
    }

    @JsonIgnore
    public Set<String> observationIds() {
        if (observations == null) {
            return Set.of();
        }
        Set<String> ids = new LinkedHashSet<>();
        for (Observation observation : observations) {
            if (observation != null && observation.getId() != null) {
                ids.add(observation.getId());
            }
        }
        return Set.copyOf(ids);
    }

    @JsonIgnore
    public boolean hasObservationId(String observationId) {
        return observationId != null && observationIds().contains(observationId);
    }
}
