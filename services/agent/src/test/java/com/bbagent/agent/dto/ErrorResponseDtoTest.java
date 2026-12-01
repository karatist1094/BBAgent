package com.bbagent.agent.dto;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.exc.UnrecognizedPropertyException;
import jakarta.validation.Validator;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@SpringBootTest
@ActiveProfiles("test")
class ErrorResponseDtoTest {

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private Validator validator;

    @ParameterizedTest
    @ValueSource(strings = {
            "06-negative-400-missing-field.json",
            "07-negative-400-unsupported-version.json",
            "08-negative-400-unknown-field.json",
            "09-negative-400-empty-allowed-actions.json",
            "10-negative-400-invalid-allowed-action.json",
            "11-negative-400-malformed-json-unreadable-trace.json",
            "12-negative-400-invalid-trace-id.json",
            "13-error-401-missing-credentials-i2.json",
            "14-error-502-invalid-model-output.json",
            "15-error-503-model-unavailable.json",
            "16-error-504-model-timeout.json"
    })
    void allErrorContractExamplesDeserializeValidateAndPreserveStepIdNullAndEmptyDetails(String filename)
            throws Exception {
        JsonNode example = ContractExampleSupport.loadExample(objectMapper, filename);
        JsonNode expectedNode = example.get("expected_response");
        ErrorResponse response = objectMapper.treeToValue(expectedNode, ErrorResponse.class);

        assertThat(validator.validate(response)).isEmpty();
        JsonNode serialized = objectMapper.readTree(objectMapper.writeValueAsString(response));
        assertThat(serialized).isEqualTo(expectedNode);
        assertThat(serialized.has("step_id")).isTrue();
        assertThat(serialized.has("details")).isTrue();
    }

    @Test
    void factoryMethodsSetRetryableAndValidateRequiredFields() {
        ErrorResponse validation = ErrorResponse.of(
                ErrorCode.VALIDATION_ERROR,
                "Request validation failed",
                "t1",
                "s2",
                List.of(ErrorDetail.builder().field("message").reason("must not be blank").build()));
        assertThat(validator.validate(validation)).isEmpty();
        assertThat(validation.getRetryable()).isFalse();

        ErrorResponse unavailable = ErrorResponse.of(
                ErrorCode.MODEL_UNAVAILABLE,
                "LLM provider is unavailable",
                "t1",
                null);
        assertThat(validator.validate(unavailable)).isEmpty();
        assertThat(unavailable.getRetryable()).isTrue();
        assertThat(unavailable.getStepId()).isNull();
        assertThat(unavailable.getDetails()).isEmpty();
    }

    @Test
    void errorResponseRejectsBlankRequiredFieldsAndUnknownProperties() throws Exception {
        ErrorResponse invalid = ErrorResponse.builder()
                .code(" ")
                .message("")
                .traceId(" ")
                .stepId(null)
                .retryable(null)
                .details(null)
                .build();

        assertThat(validator.validate(invalid))
                .extracting(v -> v.getPropertyPath().toString())
                .containsExactlyInAnyOrder("code", "message", "traceId", "retryable", "details");

        String unknownFieldJson = """
                {"code":"validation_error","message":"bad","trace_id":"t1","step_id":null,"retryable":false,"details":[],"extra":1}""";
        assertThatThrownBy(() -> objectMapper.readValue(unknownFieldJson, ErrorResponse.class))
                .isInstanceOf(UnrecognizedPropertyException.class);
    }
}
