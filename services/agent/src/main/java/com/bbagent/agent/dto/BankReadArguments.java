package com.bbagent.agent.dto;

import com.bbagent.agent.dto.jackson.BankReadArgumentsDeserializer;
import com.bbagent.agent.dto.validation.ValidBankReadArguments;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.annotation.JsonDeserialize;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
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
@ValidBankReadArguments
@JsonDeserialize(using = BankReadArgumentsDeserializer.class)
public final class BankReadArguments implements ActionArguments {

    @NotNull(message = "must not be null")
    @JsonProperty("operation")
    private final BankReadOperation operation;

    @NotNull(message = "must not be null")
    @Valid
    @JsonProperty("filters")
    private final BankReadFilters filters;
}
