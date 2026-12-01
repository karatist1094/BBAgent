package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.ErrorDetail;
import com.bbagent.agent.dto.ErrorResponse;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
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
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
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
