package com.bbagent.agent.step.contract;

import com.bbagent.agent.step.contract.jackson.DraftArgumentsDeserializer;
import com.bbagent.agent.step.contract.validation.NullableNotBlank;
import com.bbagent.agent.step.contract.validation.ValidIsoDate;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import tools.jackson.databind.annotation.JsonDeserialize;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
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
@JsonDeserialize(using = DraftArgumentsDeserializer.class)
public final class DraftArguments implements ActionArguments {

    @NotBlank(message = "must not be blank")
    @JsonProperty("account_id")
    private final String accountId;

    @NotBlank(message = "must not be blank")
    @JsonProperty("counterparty_id")
    private final String counterpartyId;

    @NotBlank(message = "must not be blank")
    @Pattern(
            regexp = "^(?!0+(\\.0{1,2})?$)\\d+(\\.\\d{1,2})?$",
            message = "must be a strictly positive decimal string")
    @JsonProperty("amount")
    private final String amount;

    @NotBlank(message = "must not be blank")
    @Pattern(regexp = "^[A-Z]{3}$", message = "must be a 3-letter uppercase ISO currency code")
    @JsonProperty("currency")
    private final String currency;

    @NotBlank(message = "must not be blank")
    @Size(max = 210, message = "length must be at most 210")
    @JsonProperty("purpose")
    private final String purpose;

    @ValidIsoDate
    @JsonProperty("execution_date")
    private final String executionDate;

    @NullableNotBlank
    @JsonProperty("source_document_id")
    private final String sourceDocumentId;

    @Pattern(regexp = "^\\d+(\\.\\d{1,2})?$", message = "must be a non-negative decimal string")
    @JsonProperty("min_balance")
    private final String minBalance;
}
