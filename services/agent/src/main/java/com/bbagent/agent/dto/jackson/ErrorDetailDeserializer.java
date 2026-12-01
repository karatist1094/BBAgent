package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.ErrorDetail;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public final class ErrorDetailDeserializer extends StrictObjectDeserializer<ErrorDetail> {

    private static final Set<String> KNOWN_FIELDS = Set.of("field", "reason");

    public ErrorDetailDeserializer() {
        super(ErrorDetail.class, KNOWN_FIELDS);
    }

    @Override
    protected ErrorDetail deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
        return ErrorDetail.builder()
                .field(StrictJsonSupport.readOptionalString(parser, node, "field"))
                .reason(StrictJsonSupport.readOptionalString(parser, node, "reason"))
                .build();
    }
}
