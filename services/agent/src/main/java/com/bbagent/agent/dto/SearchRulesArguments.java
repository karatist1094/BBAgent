package com.bbagent.agent.dto;

import com.bbagent.agent.dto.jackson.SearchRulesArgumentsDeserializer;
import com.bbagent.agent.dto.validation.NullableNotBlank;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.annotation.JsonDeserialize;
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
@JsonDeserialize(using = SearchRulesArgumentsDeserializer.class)
public final class SearchRulesArguments implements ActionArguments {

    @NotBlank(message = "must not be blank")
    @Size(max = 500, message = "length must be at most 500")
    @JsonProperty("query")
    private final String query;

    @NullableNotBlank
    @JsonProperty("rule_id")
    private final String ruleId;

    @NullableNotBlank
    @JsonProperty("rule_version")
    private final String ruleVersion;
}
