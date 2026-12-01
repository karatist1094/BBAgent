package com.bbagent.agent.dto;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.exc.InvalidFormatException;
import com.fasterxml.jackson.databind.exc.MismatchedInputException;
import com.fasterxml.jackson.databind.exc.UnrecognizedPropertyException;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import jakarta.validation.ConstraintViolation;
import jakarta.validation.Validator;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

import java.time.Instant;
import java.util.List;
import java.util.Set;
import java.util.stream.IntStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@SpringBootTest
@ActiveProfiles("test")
class StepRequestDtoTest {

    private static final String EXACT_README_REQUEST = """
            {"schema_version":1,"run_id":"r1","step_id":"s2","trace_id":"t1","message":"Заплати Агро 300 BYN","history":[],"observations":[{"id":"obs1","candidates":[{"id":"c1","name":"Агро-Плюс"},{"id":"c2","name":"Агро Сервис"}]}],"allowed_actions":["clarify","answer"]}""";

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private Validator validator;

    @Test
    void exactReadmePositiveRequestDeserializesValidatesAndRoundTrips() throws Exception {
        StepRequest request = objectMapper.readValue(EXACT_README_REQUEST, StepRequest.class);

        assertThat(validator.validate(request)).isEmpty();
        assertThat(request.getSchemaVersion()).isEqualTo(1);
        assertThat(request.getRunId()).isEqualTo("r1");
        assertThat(request.getStepId()).isEqualTo("s2");
        assertThat(request.getTraceId()).isEqualTo("t1");
        assertThat(request.getMessage()).isEqualTo("Заплати Агро 300 BYN");
        assertThat(request.getHistory()).isEmpty();
        assertThat(request.getObservations()).hasSize(1);
        assertThat(request.getObservations().get(0).getId()).isEqualTo("obs1");
        assertThat(request.getObservations().get(0).getCandidates())
                .extracting(Candidate::getId, Candidate::getName)
                .containsExactly(
                        org.assertj.core.groups.Tuple.tuple("c1", "Агро-Плюс"),
                        org.assertj.core.groups.Tuple.tuple("c2", "Агро Сервис"));
        assertThat(request.getAllowedActions()).containsExactly("clarify", "answer");
        assertThat(request.isActionAllowed(ActionType.CLARIFY)).isTrue();
        assertThat(request.isActionAllowed(ActionType.DRAFT)).isFalse();
        assertThat(request.hasObservationId("obs1")).isTrue();

        JsonNode originalTree = objectMapper.readTree(EXACT_README_REQUEST);
        JsonNode roundTripTree = objectMapper.readTree(objectMapper.writeValueAsString(request));
        assertThat(roundTripTree).isEqualTo(originalTree);
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "01-positive-readme-clarify.json",
            "02-positive-bank-read-s1.json",
            "03-positive-draft-s8.json",
            "04-positive-search-rules-s7.json",
            "05-positive-answer-s7.json",
            "13-error-401-missing-credentials-i2.json",
            "14-error-502-invalid-model-output.json",
            "15-error-503-model-unavailable.json",
            "16-error-504-model-timeout.json"
    })
    void validContractExampleRequestsDeserializeAndPassValidation(String filename) throws Exception {
        JsonNode example = ContractExampleSupport.loadExample(objectMapper, filename);
        StepRequest request = objectMapper.treeToValue(example.get("request"), StepRequest.class);

        assertThat(validator.validate(request)).isEmpty();
    }

    @Test
    void fieldOrderDoesNotAffectDeserializationOrValidation() throws Exception {
        String reorderedJson = """
                {
                  "allowed_actions": ["clarify", "answer"],
                  "observations": [
                    {
                      "candidates": [
                        {"name": "Агро-Плюс", "id": "c1"},
                        {"name": "Агро Сервис", "id": "c2"}
                      ],
                      "id": "obs1"
                    }
                  ],
                  "history": [],
                  "message": "Заплати Агро 300 BYN",
                  "trace_id": "t1",
                  "step_id": "s2",
                  "run_id": "r1",
                  "schema_version": 1
                }""";

        StepRequest baseline = objectMapper.readValue(EXACT_README_REQUEST, StepRequest.class);
        StepRequest reordered = objectMapper.readValue(reorderedJson, StepRequest.class);

        assertThat(validator.validate(reordered)).isEmpty();
        assertThat(reordered).isEqualTo(baseline);
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "schema_version",
            "run_id",
            "step_id",
            "trace_id",
            "message",
            "history",
            "observations",
            "allowed_actions"
    })
    void missingEachRequiredTopLevelFieldFailsValidation(String missingField) throws Exception {
        ObjectNode root = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        root.remove(missingField);

        StepRequest request = objectMapper.treeToValue(root, StepRequest.class);
        Set<ConstraintViolation<StepRequest>> violations = validator.validate(request);

        assertThat(violations).isNotEmpty();
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "schema_version",
            "run_id",
            "step_id",
            "trace_id",
            "message",
            "history",
            "observations",
            "allowed_actions"
    })
    void nullForEachRequiredTopLevelFieldFailsValidation(String nullField) throws Exception {
        ObjectNode root = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        root.putNull(nullField);

        StepRequest request = objectMapper.treeToValue(root, StepRequest.class);
        Set<ConstraintViolation<StepRequest>> violations = validator.validate(request);

        assertThat(violations).isNotEmpty();
    }

    @Test
    void contractMissingFieldExampleProducesValidationViolationOnMessage() throws Exception {
        JsonNode example = ContractExampleSupport.loadExample(
                objectMapper, "06-negative-400-missing-field.json");
        StepRequest request = objectMapper.treeToValue(example.get("request"), StepRequest.class);

        Set<ConstraintViolation<StepRequest>> violations = validator.validate(request);
        assertThat(violations)
                .extracting(v -> v.getPropertyPath().toString())
                .contains("message");
    }

    @ParameterizedTest
    @ValueSource(ints = {-1, 0, 2, 99})
    void unsupportedSchemaVersionTriggersSupportedSchemaVersionViolation(int version) throws Exception {
        ObjectNode root = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        root.put("schema_version", version);

        StepRequest request = objectMapper.treeToValue(root, StepRequest.class);
        Set<ConstraintViolation<StepRequest>> violations = validator.validate(request);

        assertThat(violations).hasSize(1);
        ConstraintViolation<StepRequest> violation = violations.iterator().next();
        assertThat(violation.getPropertyPath().toString()).isEqualTo("schemaVersion");
        assertThat(violation.getConstraintDescriptor().getAnnotation().annotationType().getSimpleName())
                .isEqualTo("SupportedSchemaVersion");
    }

    @Test
    void contractUnsupportedVersionExampleTriggersViolation() throws Exception {
        JsonNode example = ContractExampleSupport.loadExample(
                objectMapper, "07-negative-400-unsupported-version.json");
        StepRequest request = objectMapper.treeToValue(example.get("request"), StepRequest.class);

        Set<ConstraintViolation<StepRequest>> violations = validator.validate(request);
        assertThat(violations)
                .extracting(v -> v.getPropertyPath().toString())
                .containsExactly("schemaVersion");
    }

    @Test
    void unknownFieldsAreRejectedOnRootAndHistoryItemEvenWithDefaultObjectMapper() throws Exception {
        JsonNode unknownRootExample = ContractExampleSupport.loadExample(
                objectMapper, "08-negative-400-unknown-field.json");
        String unknownRootJson = objectMapper.writeValueAsString(unknownRootExample.get("request"));

        assertThatThrownBy(() -> objectMapper.readValue(unknownRootJson, StepRequest.class))
                .isInstanceOf(UnrecognizedPropertyException.class)
                .hasMessageContaining("unexpected_field");

        String camelCaseJson = EXACT_README_REQUEST.replace("\"schema_version\"", "\"schemaVersion\"");
        assertThatThrownBy(() -> objectMapper.readValue(camelCaseJson, StepRequest.class))
                .isInstanceOf(UnrecognizedPropertyException.class)
                .hasMessageContaining("schemaVersion");

        ObjectNode historyUnknown = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        ArrayNode historyArray = objectMapper.createArrayNode();
        historyArray.addObject()
                .put("role", "user")
                .put("content", "Привет")
                .put("extra_history_field", "bad");
        historyUnknown.set("history", historyArray);

        String historyUnknownJson = objectMapper.writeValueAsString(historyUnknown);
        assertThatThrownBy(() -> objectMapper.readValue(historyUnknownJson, StepRequest.class))
                .isInstanceOf(UnrecognizedPropertyException.class)
                .hasMessageContaining("extra_history_field");
    }

    @Test
    void invalidTypesAreRejectedStrictlyWithoutCoercion() {
        List<String> invalidSchemaVersions = List.of(
                EXACT_README_REQUEST.replace("\"schema_version\":1", "\"schema_version\":\"1\""),
                EXACT_README_REQUEST.replace("\"schema_version\":1", "\"schema_version\":1.0"),
                EXACT_README_REQUEST.replace("\"schema_version\":1", "\"schema_version\":1.5"),
                EXACT_README_REQUEST.replace("\"schema_version\":1", "\"schema_version\":true"),
                EXACT_README_REQUEST.replace("\"run_id\":\"r1\"", "\"run_id\":123"),
                EXACT_README_REQUEST.replace("\"message\":\"Заплати Агро 300 BYN\"", "\"message\":true"),
                EXACT_README_REQUEST.replace("\"allowed_actions\":[\"clarify\",\"answer\"]", "\"allowed_actions\":[123]")
        );

        for (String payload : invalidSchemaVersions) {
            assertThatThrownBy(() -> objectMapper.readValue(payload, StepRequest.class))
                    .isInstanceOf(InvalidFormatException.class);
        }

        List<String> mismatchedContainers = List.of(
                EXACT_README_REQUEST.replace("\"history\":[]", "\"history\":{}"),
                EXACT_README_REQUEST.replace("\"observations\":[{\"id\":\"obs1\",\"candidates\":[{\"id\":\"c1\",\"name\":\"Агро-Плюс\"},{\"id\":\"c2\",\"name\":\"Агро Сервис\"}]}]", "\"observations\":{}"),
                EXACT_README_REQUEST.replace("\"allowed_actions\":[\"clarify\",\"answer\"]", "\"allowed_actions\":\"clarify\""),
                EXACT_README_REQUEST.replace("\"history\":[]", "\"history\":[\"bad\"]"),
                "[]",
                "\"string\"",
                "42"
        );

        for (String payload : mismatchedContainers) {
            assertThatThrownBy(() -> objectMapper.readValue(payload, StepRequest.class))
                    .isInstanceOf(MismatchedInputException.class);
        }

        ObjectMapper standaloneMapper = new ObjectMapper();
        String stringVersion = EXACT_README_REQUEST.replace("\"schema_version\":1", "\"schema_version\":\"1\"");
        assertThatThrownBy(() -> standaloneMapper.readValue(stringVersion, StepRequest.class))
                .isInstanceOf(InvalidFormatException.class);
    }

    @Test
    void malformedJsonIsRejected() throws Exception {
        JsonNode malformedExample = ContractExampleSupport.loadExample(
                objectMapper, "11-negative-400-malformed-json-unreadable-trace.json");
        String truncated = malformedExample.get("raw_request").asText();

        assertThatThrownBy(() -> objectMapper.readValue(truncated, StepRequest.class))
                .isInstanceOf(JsonProcessingException.class);
        assertThatThrownBy(() -> objectMapper.readValue("", StepRequest.class))
                .isInstanceOf(JsonProcessingException.class);
        assertThatThrownBy(() -> objectMapper.readValue("{invalid", StepRequest.class))
                .isInstanceOf(JsonProcessingException.class);
    }

    @Test
    void allowedActionsRulesRejectEmptyDuplicatesNullsAndUnknownActions() throws Exception {
        JsonNode emptyActions = ContractExampleSupport.loadExample(
                objectMapper, "09-negative-400-empty-allowed-actions.json");
        StepRequest emptyRequest = objectMapper.treeToValue(emptyActions.get("request"), StepRequest.class);
        assertThat(validator.validate(emptyRequest))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("allowedActions");

        JsonNode invalidAction = ContractExampleSupport.loadExample(
                objectMapper, "10-negative-400-invalid-allowed-action.json");
        StepRequest badActionRequest = objectMapper.treeToValue(invalidAction.get("request"), StepRequest.class);
        Set<ConstraintViolation<StepRequest>> badActionViolations = validator.validate(badActionRequest);
        assertThat(badActionViolations).hasSize(1);
        ConstraintViolation<StepRequest> violation = badActionViolations.iterator().next();
        assertThat(violation.getPropertyPath().toString()).isEqualTo("allowedActions[0].<list element>");
        assertThat(violation.getMessage()).contains("confirm_payment");

        ObjectNode duplicateActions = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        duplicateActions.putArray("allowed_actions").add("answer").add("answer");
        assertThat(validator.validate(objectMapper.treeToValue(duplicateActions, StepRequest.class))).isNotEmpty();

        ObjectNode nullElementActions = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        nullElementActions.putArray("allowed_actions").add("clarify").addNull();
        assertThat(validator.validate(objectMapper.treeToValue(nullElementActions, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("allowedActions[1].<list element>");

        ObjectNode s11Actions = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        s11Actions.putArray("allowed_actions").add("cancel_draft").add("answer");
        assertThat(validator.validate(objectMapper.treeToValue(s11Actions, StepRequest.class))).isEmpty();
    }

    @Test
    void traceIdAndBlankStringsAndCollectionLimitsAreValidated() throws Exception {
        JsonNode invalidTraceExample = ContractExampleSupport.loadExample(
                objectMapper, "12-negative-400-invalid-trace-id.json");
        StepRequest invalidTraceRequest = objectMapper.treeToValue(
                invalidTraceExample.get("request"), StepRequest.class);
        assertThat(validator.validate(invalidTraceRequest))
                .extracting(v -> v.getPropertyPath().toString())
                .containsExactly("traceId");

        ObjectNode badCharsTrace = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        badCharsTrace.put("trace_id", "bad trace id!");
        assertThat(validator.validate(objectMapper.treeToValue(badCharsTrace, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .containsExactly("traceId");

        ObjectNode blankMessage = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        blankMessage.put("message", "   ");
        assertThat(validator.validate(objectMapper.treeToValue(blankMessage, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .containsExactly("message");

        ObjectNode tooManyHistory = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        ArrayNode historyArray = tooManyHistory.putArray("history");
        IntStream.range(0, 51).forEach(i ->
                historyArray.addObject().put("role", "user").put("content", "msg " + i));
        assertThat(validator.validate(objectMapper.treeToValue(tooManyHistory, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("history");

        ObjectNode nullHistoryItem = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        nullHistoryItem.putArray("history").addNull();
        assertThat(validator.validate(objectMapper.treeToValue(nullHistoryItem, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("history[0].<list element>");

        ObjectNode nullObservation = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        nullObservation.putArray("observations").addNull();
        assertThat(validator.validate(objectMapper.treeToValue(nullObservation, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("observations[0].<list element>");
    }

    @Test
    void observationsRejectDuplicateIdsExplicitNullCandidatesAndValidateOpenFields() throws Exception {
        ObjectNode duplicateObs = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        ArrayNode obsArray = duplicateObs.putArray("observations");
        obsArray.addObject().put("id", "obs1");
        obsArray.addObject().put("id", "obs1");
        assertThat(validator.validate(objectMapper.treeToValue(duplicateObs, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("observations");

        String explicitNullCandidates = EXACT_README_REQUEST.replace(
                "\"candidates\":[{\"id\":\"c1\",\"name\":\"Агро-Плюс\"},{\"id\":\"c2\",\"name\":\"Агро Сервис\"}]",
                "\"candidates\":null");
        assertThatThrownBy(() -> objectMapper.readValue(explicitNullCandidates, StepRequest.class))
                .isInstanceOf(InvalidFormatException.class)
                .hasMessageContaining("candidates");

        ObjectNode extendedObs = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        ObjectNode obsNode = (ObjectNode) extendedObs.get("observations").get(0);
        obsNode.put("custom_bank_tag", "synthetic-v1");
        StepRequest parsed = objectMapper.treeToValue(extendedObs, StepRequest.class);
        assertThat(validator.validate(parsed)).isEmpty();
        assertThat(parsed.getObservations().get(0).getAdditionalFields())
                .containsEntry("custom_bank_tag", "synthetic-v1");

        ObjectNode tooManyObs = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        ArrayNode manyObs = tooManyObs.putArray("observations");
        IntStream.range(0, 21).forEach(i -> manyObs.addObject().put("id", "obs" + i));
        assertThat(validator.validate(objectMapper.treeToValue(tooManyObs, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("observations");

        ObjectNode invalidCandidate = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        ArrayNode candidates = invalidCandidate.withArray("observations").get(0).withArray("candidates");
        ((ObjectNode) candidates.get(0)).put("id", " ");
        ((ObjectNode) candidates.get(1)).put("name", "");
        assertThat(validator.validate(objectMapper.treeToValue(invalidCandidate, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("observations[0].candidates[0].id", "observations[0].candidates[1].name");

        ObjectNode badObsShape = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        ((ObjectNode) badObsShape.get("observations").get(0)).put("balance", "not_an_object");
        String badObsJson = objectMapper.writeValueAsString(badObsShape);
        assertThatThrownBy(() -> objectMapper.readValue(badObsJson, StepRequest.class))
                .isInstanceOf(MismatchedInputException.class);
    }

    @Test
    void historyItemValidatesRoleActionAndTimestampWithTimezone() throws Exception {
        ObjectNode validRoot = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        ArrayNode historyArray = validRoot.putArray("history");
        historyArray.addObject()
                .put("role", "assistant")
                .put("content", "Уточнение")
                .put("step_id", "s1")
                .put("action", "clarify")
                .put("timestamp", "2026-12-01T12:15:30+03:00");

        StepRequest parsed = objectMapper.treeToValue(validRoot, StepRequest.class);
        assertThat(validator.validate(parsed)).isEmpty();
        HistoryItem item = parsed.getHistory().get(0);
        assertThat(item.roleEnum()).contains(HistoryRole.ASSISTANT);
        assertThat(item.actionEnum()).contains(ActionType.CLARIFY);
        assertThat(item.getTimestamp()).isEqualTo(Instant.parse("2026-12-01T09:15:30Z"));

        ObjectNode invalidRole = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        invalidRole.putArray("history").addObject()
                .put("role", "system")
                .put("content", "bad");
        assertThat(validator.validate(objectMapper.treeToValue(invalidRole, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("history[0].role");

        ObjectNode invalidHistoryAction = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        invalidHistoryAction.putArray("history").addObject()
                .put("role", "step")
                .put("content", " ")
                .put("action", "confirm_payment");
        assertThat(validator.validate(objectMapper.treeToValue(invalidHistoryAction, StepRequest.class)))
                .extracting(v -> v.getPropertyPath().toString())
                .contains("history[0].content", "history[0].action");

        ObjectNode invalidHistoryArgs = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        invalidHistoryArgs.putArray("history").addObject()
                .put("role", "step")
                .put("content", "ok")
                .put("arguments", "not_an_object");
        String badHistoryArgsJson = objectMapper.writeValueAsString(invalidHistoryArgs);
        assertThatThrownBy(() -> objectMapper.readValue(badHistoryArgsJson, StepRequest.class))
                .isInstanceOf(MismatchedInputException.class);

        ObjectNode invalidTimestamp = (ObjectNode) objectMapper.readTree(EXACT_README_REQUEST);
        invalidTimestamp.putArray("history").addObject()
                .put("role", "user")
                .put("content", "ok")
                .put("timestamp", "2026-12-01");
        String badTsJson = objectMapper.writeValueAsString(invalidTimestamp);
        assertThatThrownBy(() -> objectMapper.readValue(badTsJson, StepRequest.class))
                .isInstanceOf(InvalidFormatException.class);
    }
}
