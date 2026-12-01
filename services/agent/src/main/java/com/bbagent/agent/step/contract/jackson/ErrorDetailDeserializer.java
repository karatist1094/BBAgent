package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.ErrorDetail;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public final class ErrorDetailDeserializer extends StrictObjectDeserializer<ErrorDetail> {

    private static final Set<String> KNOWN_FIELDS = Set.of("field", "reason");

    public ErrorDetailDeserializer() {
        super(ErrorDetail.class, KNOWN_FIELDS);
    }

    @Override
    protected ErrorDetail deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        return ErrorDetail.builder()
                .field(StrictJsonSupport.readOptionalString(parser, node, "field"))
                .reason(StrictJsonSupport.readOptionalString(parser, node, "reason"))
                .build();
    }
}
