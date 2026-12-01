package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.AnswerArgumentsDeserializer;
import com.bbagent.agent.step.contract.validation.NullableNotBlank;
import com.bbagent.agent.step.contract.validation.UniqueStrings;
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

import java.util.List;

@Getter
@Builder
@AllArgsConstructor
@EqualsAndHashCode
@ToString
@JsonInclude(JsonInclude.Include.NON_NULL)
@JsonDeserialize(using = AnswerArgumentsDeserializer.class)
public final class AnswerArguments implements ActionArguments {

    @NotBlank(message = "must not be blank")
    @Size(max = 4000, message = "length must be at most 4000")
    @JsonProperty("text")
    private final String text;

    @NotNull(message = "must not be null")
    @UniqueStrings(message = "sources must not contain duplicate values")
    @JsonProperty("sources")
    private final List<@NotBlank(message = "must not be blank") String> sources;

    @JsonProperty("assumptions")
    private final List<@NotBlank(message = "must not be blank") String> assumptions;

    @NullableNotBlank
    @JsonProperty("next_step")
    private final String nextStep;

    @JsonIgnore
    public List<String> assumptionsOrEmpty() {
        return assumptions == null ? List.of() : assumptions;
    }
}
