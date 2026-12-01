package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.HistoryItemDeserializer;
import com.bbagent.agent.step.contract.validation.AllowedAction;
import com.bbagent.agent.step.contract.validation.NullableNotBlank;
import com.bbagent.agent.step.contract.validation.ValidHistoryRole;
import com.fasterxml.jackson.annotation.JsonIgnore;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import tools.jackson.databind.annotation.JsonDeserialize;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.ToString;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Optional;

@Getter
@Builder
@AllArgsConstructor
@EqualsAndHashCode
@ToString
@JsonInclude(JsonInclude.Include.NON_NULL)
@JsonDeserialize(using = HistoryItemDeserializer.class)
public final class HistoryItem {

    @NotNull(message = "must not be null")
    @ValidHistoryRole
    @JsonProperty("role")
    private final String role;

    @NotBlank(message = "must not be blank")
    @Size(max = 4000, message = "length must be at most 4000")
    @JsonProperty("content")
    private final String content;

    @NullableNotBlank
    @Size(max = 128, message = "length must be at most 128")
    @JsonProperty("step_id")
    private final String stepId;

    @AllowedAction
    @JsonProperty("action")
    private final String action;

    @JsonProperty("arguments")
    private final Map<String, Object> arguments;

    @JsonProperty("evidence")
    private final List<@NotBlank(message = "must not be blank") String> evidence;

    @JsonProperty("timestamp")
    private final Instant timestamp;

    @JsonIgnore
    public Optional<HistoryRole> roleEnum() {
        return HistoryRole.findByValue(role);
    }

    @JsonIgnore
    public Optional<ActionType> actionEnum() {
        return ActionType.findByValue(action);
    }
}
