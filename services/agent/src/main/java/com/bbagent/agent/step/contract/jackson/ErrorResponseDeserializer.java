package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.ErrorDetail;
import com.bbagent.agent.step.contract.ErrorResponse;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public final class ErrorResponseDeserializer extends StrictObjectDeserializer<ErrorResponse> {

    private static final Set<String> KNOWN_FIELDS = Set.of(
            "code",
            "message",
            "trace_id",
            "step_id",
            "retryable",
            "details");

    public ErrorResponseDeserializer() {
        super(ErrorResponse.class, KNOWN_FIELDS);
    }

    @Override
    protected ErrorResponse deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        return ErrorResponse.builder()
                .code(StrictJsonSupport.readOptionalString(parser, node, "code"))
                .message(StrictJsonSupport.readOptionalString(parser, node, "message"))
                .traceId(StrictJsonSupport.readOptionalString(parser, node, "trace_id"))
                .stepId(StrictJsonSupport.readOptionalString(parser, node, "step_id"))
                .retryable(StrictJsonSupport.readOptionalBoolean(parser, node, "retryable"))
                .details(StrictJsonSupport.readOptionalObjectList(
                        parser, context, node, "details", ErrorDetail.class, ErrorResponse.class))
                .build();
    }
}
