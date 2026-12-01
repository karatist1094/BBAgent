package com.bbagent.agent.dto;

import com.bbagent.agent.dto.jackson.ErrorDetailDeserializer;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.annotation.JsonDeserialize;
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
