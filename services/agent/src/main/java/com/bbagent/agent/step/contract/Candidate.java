package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.CandidateDeserializer;
import com.bbagent.agent.step.contract.validation.NullableNotBlank;
import com.fasterxml.jackson.annotation.JsonAnyGetter;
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

import java.math.BigDecimal;
import java.util.Map;

@Getter
@Builder
@AllArgsConstructor
@EqualsAndHashCode
@ToString
@JsonInclude(JsonInclude.Include.NON_NULL)
@JsonDeserialize(using = CandidateDeserializer.class)
public final class Candidate {

    @NotBlank(message = "must not be blank")
    @Size(max = 64, message = "length must be at most 64")
    @JsonProperty("id")
    private final String id;

    @NotBlank(message = "must not be blank")
    @Size(max = 256, message = "length must be at most 256")
    @JsonProperty("name")
    private final String name;

    @NullableNotBlank
    @JsonProperty("unp")
    private final String unp;

    @NullableNotBlank
    @JsonProperty("iban")
    private final String iban;

    @JsonProperty("is_known")
    private final Boolean isKnown;

    @JsonProperty("score")
    private final BigDecimal score;

    @Getter(lombok.AccessLevel.NONE)
    private final Map<String, Object> additionalFields;

    @JsonAnyGetter
    public Map<String, Object> getAdditionalFields() {
        return additionalFields;
    }
}
