package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.CancelDraftArguments;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public final class CancelDraftArgumentsDeserializer extends StrictObjectDeserializer<CancelDraftArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of("draft_id", "reason");

    public CancelDraftArgumentsDeserializer() {
        super(CancelDraftArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected CancelDraftArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
        return CancelDraftArguments.builder()
                .draftId(StrictJsonSupport.readOptionalString(parser, node, "draft_id"))
                .reason(StrictJsonSupport.readOptionalString(parser, node, "reason"))
                .build();
    }
}
