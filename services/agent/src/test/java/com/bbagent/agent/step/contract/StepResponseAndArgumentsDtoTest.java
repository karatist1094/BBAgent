package com.bbagent.agent.step.contract;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.exc.InvalidFormatException;
import tools.jackson.databind.exc.MismatchedInputException;
import tools.jackson.databind.exc.UnrecognizedPropertyException;
import jakarta.validation.ConstraintViolation;
import jakarta.validation.Validator;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

import java.util.List;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@SpringBootTest
@ActiveProfiles("test")
class StepResponseAndArgumentsDtoTest {

    private static final String EXACT_README_RESPONSE = """
            {"step_id":"s2","action":"clarify","arguments":{"question":"Кого выбрать?","candidate_ids":["c1","c2"]},"evidence":["obs1"]}""";

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private Validator validator;

    @Test
    void preservesAnswerAssumptionsAndTreatsAnOmittedListAsEmpty() {
        var noAssumptions = objectMapper.readValue("""
                {"text":"Balance available","sources":["obs1"]}
                """, AnswerArguments.class);
        var withAssumptions = objectMapper.readValue("""
                {"text":"Projected balance","sources":["obs1"],"assumptions":["No upcoming debits"]}
                """, AnswerArguments.class);

        assertThat(validator.validate(noAssumptions)).isEmpty();
        assertThat(noAssumptions.assumptionsOrEmpty()).isEmpty();
        assertThat(validator.validate(withAssumptions)).isEmpty();
        assertThat(withAssumptions.assumptionsOrEmpty()).containsExactly("No upcoming debits");
    }

    @ParameterizedTest
    @CsvSource({"2028-02-29, true", "2027-02-29, false", "2027-2-03, false"})
    void validatesForecastTargetDateAsARealIsoDate(String targetDate, boolean valid) throws Exception {
        var arguments = objectMapper.readValue("""
                {"operation":"calculate_forecast","filters":{"currency":"BYN","target_date":"%s"}}
                """.formatted(targetDate), BankReadArguments.class);
        var fields = validator.validate(arguments).stream()
                .map(violation -> violation.getPropertyPath().toString()).toList();
        if (valid) {
            assertThat(fields).isEmpty();
        } else {
            assertThat(fields).containsExactly("filters.targetDate");
        }
    }

    @Test
    void exactReadmePositiveResponseDeserializesValidatesAndRoundTrips() throws Exception {
        StepResponse response = objectMapper.readValue(EXACT_README_RESPONSE, StepResponse.class);

        assertThat(validator.validate(response)).isEmpty();
        assertThat(response.getStepId()).isEqualTo("s2");
        assertThat(response.getAction()).isEqualTo(ActionType.CLARIFY);
        assertThat(response.getArguments()).isInstanceOf(ClarifyArguments.class);
        ClarifyArguments clarify = (ClarifyArguments) response.getArguments();
        assertThat(clarify.getQuestion()).isEqualTo("Кого выбрать?");
        assertThat(clarify.getCandidateIds()).containsExactly("c1", "c2");
        assertThat(clarify.getOptions()).isNull();
        assertThat(response.getEvidence()).containsExactly("obs1");

        JsonNode expectedTree = objectMapper.readTree(EXACT_README_RESPONSE);
        JsonNode actualTree = objectMapper.readTree(objectMapper.writeValueAsString(response));
        assertThat(actualTree).isEqualTo(expectedTree);
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "01-positive-readme-clarify.json",
            "02-positive-bank-read-s1.json",
            "03-positive-draft-s8.json",
            "04-positive-search-rules-s7.json",
            "05-positive-answer-s7.json"
    })
    void allPositiveContractExampleResponsesDeserializeToExpectedSubtypeAndValidate(String filename) throws Exception {
        JsonNode example = ContractExampleSupport.loadExample(objectMapper, filename);
        StepResponse response = objectMapper.treeToValue(example.get("expected_response"), StepResponse.class);

        assertThat(validator.validate(response)).isEmpty();
        assertThat(response.getAction().matches(response.getArguments())).isTrue();
    }

    @Test
    void fieldOrderIndependenceWorksEvenWhenArgumentsAppearsBeforeAction() throws Exception {
        String argumentsFirstJson = """
                {
                  "evidence": ["obs1"],
                  "arguments": {
                    "candidate_ids": ["c1", "c2"],
                    "question": "Кого выбрать?"
                  },
                  "step_id": "s2",
                  "action": "clarify"
                }""";

        StepResponse baseline = objectMapper.readValue(EXACT_README_RESPONSE, StepResponse.class);
        StepResponse reordered = objectMapper.readValue(argumentsFirstJson, StepResponse.class);

        assertThat(validator.validate(reordered)).isEmpty();
        assertThat(reordered).isEqualTo(baseline);

        String draftArgumentsFirstJson = """
                {
                  "arguments": {
                    "source_document_id": "doc-rent-11",
                    "purpose": "Аренда",
                    "currency": "BYN",
                    "amount": "700.00",
                    "counterparty_id": "cp-1",
                    "account_id": "acc-1"
                  },
                  "evidence": ["obs1"],
                  "action": "draft",
                  "step_id": "s2"
                }""";

        StepResponse draftResponse = objectMapper.readValue(draftArgumentsFirstJson, StepResponse.class);
        assertThat(validator.validate(draftResponse)).isEmpty();
        assertThat(draftResponse.getArguments()).isInstanceOf(DraftArguments.class);
    }

    @Test
    void cancelDraftExtensionS11DeserializesAndValidates() throws Exception {
        String json = """
                {
                  "step_id": "s3",
                  "action": "cancel_draft",
                  "arguments": {
                    "draft_id": "dr-42",
                    "reason": "Пользователь отменил платёж"
                  },
                  "evidence": ["obs1"]
                }""";

        StepResponse response = objectMapper.readValue(json, StepResponse.class);
        assertThat(validator.validate(response)).isEmpty();
        assertThat(response.getAction()).isEqualTo(ActionType.CANCEL_DRAFT);
        assertThat(response.getAction().isExtension()).isTrue();
        CancelDraftArguments args = (CancelDraftArguments) response.getArguments();
        assertThat(args.getDraftId()).isEqualTo("dr-42");
        assertThat(args.getReason()).isEqualTo("Пользователь отменил платёж");
    }

    @Test
    void stepResponseRejectsMultipleDecisionsPlainTextUnknownFieldsAndBadEvidence() throws Exception {
        assertThatThrownBy(() -> objectMapper.readValue("[" + EXACT_README_RESPONSE + "," + EXACT_README_RESPONSE + "]", StepResponse.class))
                .isInstanceOf(MismatchedInputException.class);
        assertThatThrownBy(() -> objectMapper.readValue("\"Кого выбрать?\"", StepResponse.class))
                .isInstanceOf(MismatchedInputException.class);
        assertThatThrownBy(() -> objectMapper.readValue("{broken", StepResponse.class))
                .isInstanceOf(JacksonException.class);

        String unknownAction = EXACT_README_RESPONSE.replace("\"clarify\"", "\"confirm_payment\"");
        assertThatThrownBy(() -> objectMapper.readValue(unknownAction, StepResponse.class))
                .isInstanceOf(InvalidFormatException.class);

        String unknownRootField = """
                {"step_id":"s2","action":"clarify","arguments":{"question":"?"},"evidence":[],"extra":"x"}""";
        assertThatThrownBy(() -> objectMapper.readValue(unknownRootField, StepResponse.class))
                .isInstanceOf(UnrecognizedPropertyException.class);

        String unknownArgField = """
                {"step_id":"s2","action":"clarify","arguments":{"question":"?","text":"wrong"},"evidence":[]}""";
        assertThatThrownBy(() -> objectMapper.readValue(unknownArgField, StepResponse.class))
                .isInstanceOf(UnrecognizedPropertyException.class);

        String missingActionWithArgs = """
                {"step_id":"s2","arguments":{"question":"?"},"evidence":[]}""";
        assertThatThrownBy(() -> objectMapper.readValue(missingActionWithArgs, StepResponse.class))
                .isInstanceOf(MismatchedInputException.class);

        String duplicateEvidence = """
                {"step_id":"s2","action":"clarify","arguments":{"question":"?"},"evidence":["obs1","obs1"]}""";
        StepResponse dupEvidenceResponse = objectMapper.readValue(duplicateEvidence, StepResponse.class);
        assertThat(validator.validate(dupEvidenceResponse))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("evidence");

        String missingEvidenceAndStepId = """
                {"action":"clarify","arguments":{"question":"?"}}""";
        StepResponse missingResponse = objectMapper.readValue(missingEvidenceAndStepId, StepResponse.class);
        assertThat(validator.validate(missingResponse))
                .extracting(v -> v.getPropertyPath().toString())
                .containsExactlyInAnyOrder("stepId", "evidence");

        String nonObjectArguments = """
                {"step_id":"s2","action":"clarify","arguments":"bad","evidence":[]}""";
        assertThatThrownBy(() -> objectMapper.readValue(nonObjectArguments, StepResponse.class))
                .isInstanceOf(MismatchedInputException.class);

        StepResponse mismatchedArgs = StepResponse.builder()
                .stepId("s2")
                .action(ActionType.ANSWER)
                .arguments(ClarifyArguments.builder().question("?").build())
                .evidence(List.of())
                .build();
        assertThat(validator.validate(mismatchedArgs))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("arguments");
    }

    @Test
    void bankReadArgumentsAndFiltersValidateOperationsAndNullOptionals() throws Exception {
        String validForecast = """
                {
                  "step_id": "s1",
                  "action": "bank_read",
                  "arguments": {
                    "operation": "calculate_forecast",
                    "filters": {
                      "account_id": null,
                      "currency": "BYN",
                      "horizon_days": 5,
                      "payment_amount": "500.00"
                    }
                  },
                  "evidence": []
                }""";
        StepResponse forecast = objectMapper.readValue(validForecast, StepResponse.class);
        assertThat(validator.validate(forecast)).isEmpty();

        String missingPaymentId = """
                {
                  "step_id": "s1",
                  "action": "bank_read",
                  "arguments": {
                    "operation": "get_payment_status",
                    "filters": {}
                  },
                  "evidence": []
                }""";
        assertThat(validator.validate(objectMapper.readValue(missingPaymentId, StepResponse.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("arguments.filters.paymentId");

        String blankFindQuery = """
                {
                  "step_id": "s1",
                  "action": "bank_read",
                  "arguments": {
                    "operation": "find_counterparty",
                    "filters": {"query": "  "}
                  },
                  "evidence": []
                }""";
        assertThat(validator.validate(objectMapper.readValue(blankFindQuery, StepResponse.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("arguments.filters.query");

        String forecastMissingHorizonAndCurrency = """
                {
                  "step_id": "s1",
                  "action": "bank_read",
                  "arguments": {
                    "operation": "calculate_forecast",
                    "filters": {}
                  },
                  "evidence": []
                }""";
        Set<ConstraintViolation<StepResponse>> forecastViolations = validator.validate(
                objectMapper.readValue(forecastMissingHorizonAndCurrency, StepResponse.class));
        assertThat(forecastViolations)
                .extracting(v -> v.getPropertyPath().toString())
                .contains("arguments.filters.currency", "arguments.filters.horizonDays");

        String invalidCalendarDate = """
                {
                  "step_id": "s1",
                  "action": "bank_read",
                  "arguments": {
                    "operation": "calculate_forecast",
                    "filters": {
                      "currency": "BYN",
                      "target_date": "2026-02-30"
                    }
                  },
                  "evidence": []
                }""";
        assertThat(validator.validate(objectMapper.readValue(invalidCalendarDate, StepResponse.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("arguments.filters.targetDate");

        String numericMinAmount = """
                {
                  "step_id": "s1",
                  "action": "bank_read",
                  "arguments": {
                    "operation": "get_transactions",
                    "filters": {"min_amount": 100}
                  },
                  "evidence": []
                }""";
        assertThatThrownBy(() -> objectMapper.readValue(numericMinAmount, StepResponse.class))
                .isInstanceOf(InvalidFormatException.class);

        String unknownFilter = """
                {
                  "step_id": "s1",
                  "action": "bank_read",
                  "arguments": {
                    "operation": "list_accounts",
                    "filters": {"unknown_filter": "x"}
                  },
                  "evidence": []
                }""";
        assertThatThrownBy(() -> objectMapper.readValue(unknownFilter, StepResponse.class))
                .isInstanceOf(UnrecognizedPropertyException.class);

        String invalidDirection = """
                {
                  "step_id": "s1",
                  "action": "bank_read",
                  "arguments": {
                    "operation": "get_transactions",
                    "filters": {"direction": "outbound"}
                  },
                  "evidence": []
                }""";
        assertThatThrownBy(() -> objectMapper.readValue(invalidDirection, StepResponse.class))
                .isInstanceOf(InvalidFormatException.class);

        String outOfBoundsFilters = """
                {
                  "step_id": "s1",
                  "action": "bank_read",
                  "arguments": {
                    "operation": "get_transactions",
                    "filters": {"limit": 101, "horizon_days": 366, "currency": "byn"}
                  },
                  "evidence": []
                }""";
        assertThat(validator.validate(objectMapper.readValue(outOfBoundsFilters, StepResponse.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .containsExactlyInAnyOrder(
                        "arguments.filters.limit",
                        "arguments.filters.horizonDays",
                        "arguments.filters.currency");
    }

    @Test
    void draftSearchRulesClarifyAnswerAndCancelDraftEnforceFieldConstraints() throws Exception {
        String zeroDraft = """
                {
                  "step_id": "s2",
                  "action": "draft",
                  "arguments": {
                    "account_id": "acc-1",
                    "counterparty_id": "cp-1",
                    "amount": "0.00",
                    "currency": "BYN",
                    "purpose": "Оплата",
                    "execution_date": null,
                    "source_document_id": null
                  },
                  "evidence": ["obs1"]
                }""";
        assertThat(validator.validate(objectMapper.readValue(zeroDraft, StepResponse.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("arguments.amount");

        String numericAmountDraft = zeroDraft.replace("\"0.00\"", "300");
        assertThatThrownBy(() -> objectMapper.readValue(numericAmountDraft, StepResponse.class))
                .isInstanceOf(InvalidFormatException.class);

        String invalidDraftDatesAndLengths = """
                {
                  "step_id": "s2",
                  "action": "draft",
                  "arguments": {
                    "account_id": "acc-1",
                    "counterparty_id": "cp-1",
                    "amount": "1500.00",
                    "currency": "byn",
                    "purpose": "%s",
                    "execution_date": "2026-02-29",
                    "source_document_id": "  "
                  },
                  "evidence": ["obs1"]
                }""".formatted("а".repeat(211));
        assertThat(validator.validate(objectMapper.readValue(invalidDraftDatesAndLengths, StepResponse.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .containsExactlyInAnyOrder(
                        "arguments.currency",
                        "arguments.purpose",
                        "arguments.executionDate",
                        "arguments.sourceDocumentId");

        String validSearchWithNulls = """
                {
                  "step_id": "s4",
                  "action": "search_rules",
                  "arguments": {
                    "query": "Лимит платежа",
                    "rule_id": null,
                    "rule_version": null
                  },
                  "evidence": ["obs1"]
                }""";
        assertThat(validator.validate(objectMapper.readValue(validSearchWithNulls, StepResponse.class))).isEmpty();

        String clarifyWithOptions = """
                {
                  "step_id": "s1",
                  "action": "clarify",
                  "arguments": {
                    "question": "Укажите валюту расчёта",
                    "options": ["BYN", "USD"]
                  },
                  "evidence": []
                }""";
        StepResponse clarifyResponse = objectMapper.readValue(clarifyWithOptions, StepResponse.class);
        assertThat(validator.validate(clarifyResponse)).isEmpty();
        ClarifyArguments clarifyArgs = (ClarifyArguments) clarifyResponse.getArguments();
        assertThat(clarifyArgs.candidateIdsOrEmpty()).isEmpty();
        assertThat(clarifyArgs.optionsOrEmpty()).containsExactly("BYN", "USD");

        String answerMissingSources = """
                {
                  "step_id": "s5",
                  "action": "answer",
                  "arguments": {
                    "text": "Ответ"
                  },
                  "evidence": []
                }""";
        assertThat(validator.validate(objectMapper.readValue(answerMissingSources, StepResponse.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("arguments.sources");

        String invalidCancelDraft = """
                {
                  "step_id": "s3",
                  "action": "cancel_draft",
                  "arguments": {
                    "draft_id": "   "
                  },
                  "evidence": []
                }""";
        assertThat(validator.validate(objectMapper.readValue(invalidCancelDraft, StepResponse.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("arguments.draftId");
    }
}
