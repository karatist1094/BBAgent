package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.CancelDraftArguments;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public final class CancelDraftArgumentsDeserializer extends StrictObjectDeserializer<CancelDraftArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of("draft_id", "reason");

    public CancelDraftArgumentsDeserializer() {
        super(CancelDraftArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected CancelDraftArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        return CancelDraftArguments.builder()
                .draftId(StrictJsonSupport.readOptionalString(parser, node, "draft_id"))
                .reason(StrictJsonSupport.readOptionalString(parser, node, "reason"))
                .build();
    }
}
