package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.ObservationDeserializer;
import com.bbagent.agent.step.contract.validation.NullableNotBlank;
import com.fasterxml.jackson.annotation.JsonAnyGetter;
import com.fasterxml.jackson.annotation.JsonIgnore;
import com.fasterxml.jackson.annotation.JsonInclude;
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
import java.util.Map;

@Getter
@Builder
@AllArgsConstructor
@EqualsAndHashCode
@ToString
@JsonInclude(JsonInclude.Include.NON_NULL)
@JsonDeserialize(using = ObservationDeserializer.class)
public final class Observation {

    @NotBlank(message = "must not be blank")
    @Size(max = 64, message = "length must be at most 64")
    @JsonProperty("id")
    private final String id;

    @NullableNotBlank
    @Size(max = 64, message = "length must be at most 64")
    @JsonProperty("kind")
    private final String kind;

    @NullableNotBlank
    @Size(max = 64, message = "length must be at most 64")
    @JsonProperty("source")
    private final String source;

    @JsonProperty("candidates")
    private final List<@NotNull(message = "must not be null") @Valid Candidate> candidates;

    @JsonProperty("accounts")
    private final List<@NotNull(message = "must not be null") Map<String, Object>> accounts;

    @JsonProperty("balance")
    private final Map<String, Object> balance;

    @JsonProperty("transactions")
    private final List<@NotNull(message = "must not be null") Map<String, Object>> transactions;

    @JsonProperty("document")
    private final Map<String, Object> document;

    @JsonProperty("draft")
    private final Map<String, Object> draft;

    @JsonProperty("rejection")
    private final Map<String, Object> rejection;

    @JsonProperty("forecast")
    private final Map<String, Object> forecast;

    @JsonProperty("rules")
    private final List<@NotNull(message = "must not be null") Map<String, Object>> rules;

    @Getter(lombok.AccessLevel.NONE)
    private final Map<String, Object> additionalFields;

    @JsonAnyGetter
    public Map<String, Object> getAdditionalFields() {
        return additionalFields;
    }

    @JsonIgnore
    public List<Candidate> candidatesOrEmpty() {
        return candidates == null ? List.of() : candidates;
    }
}
