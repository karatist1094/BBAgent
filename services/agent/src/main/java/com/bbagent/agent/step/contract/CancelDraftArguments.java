package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.CancelDraftArgumentsDeserializer;
import com.bbagent.agent.step.contract.validation.NullableNotBlank;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import tools.jackson.databind.annotation.JsonDeserialize;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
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
@JsonInclude(JsonInclude.Include.NON_NULL)
@JsonDeserialize(using = CancelDraftArgumentsDeserializer.class)
public final class CancelDraftArguments implements ActionArguments {

    @NotBlank(message = "must not be blank")
    @JsonProperty("draft_id")
    private final String draftId;

    @NullableNotBlank
    @Size(max = 200, message = "length must be at most 200")
    @JsonProperty("reason")
    private final String reason;
}
