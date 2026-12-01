package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.ClarifyArgumentsDeserializer;
import com.bbagent.agent.step.contract.validation.UniqueStrings;
import com.fasterxml.jackson.annotation.JsonIgnore;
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

import java.util.List;

@Getter
@Builder
@AllArgsConstructor
@EqualsAndHashCode
@ToString
@JsonInclude(JsonInclude.Include.NON_NULL)
@JsonDeserialize(using = ClarifyArgumentsDeserializer.class)
public final class ClarifyArguments implements ActionArguments {

    @NotBlank(message = "must not be blank")
    @Size(max = 1000, message = "length must be at most 1000")
    @JsonProperty("question")
    private final String question;

    @UniqueStrings(message = "candidate_ids must not contain duplicate values")
    @JsonProperty("candidate_ids")
    private final List<@NotBlank(message = "must not be blank") String> candidateIds;

    @UniqueStrings(message = "options must not contain duplicate values")
    @JsonProperty("options")
    private final List<@NotBlank(message = "must not be blank") String> options;

    @JsonIgnore
    public List<String> candidateIdsOrEmpty() {
        return candidateIds == null ? List.of() : candidateIds;
    }

    @JsonIgnore
    public List<String> optionsOrEmpty() {
        return options == null ? List.of() : options;
    }
}
