package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.HistoryItem;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public final class HistoryItemDeserializer extends StrictObjectDeserializer<HistoryItem> {

    private static final Set<String> KNOWN_FIELDS = Set.of(
            "role",
            "content",
            "step_id",
            "action",
            "arguments",
            "evidence",
            "timestamp");

    public HistoryItemDeserializer() {
        super(HistoryItem.class, KNOWN_FIELDS);
    }

    @Override
    protected HistoryItem deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        return HistoryItem.builder()
                .role(StrictJsonSupport.readOptionalString(parser, node, "role"))
                .content(StrictJsonSupport.readOptionalString(parser, node, "content"))
                .stepId(StrictJsonSupport.readOptionalString(parser, node, "step_id"))
                .action(StrictJsonSupport.readOptionalString(parser, node, "action"))
                .arguments(StrictJsonSupport.readOptionalObjectMap(parser, node, "arguments", HistoryItem.class))
                .evidence(StrictJsonSupport.readOptionalStringList(parser, node, "evidence", HistoryItem.class))
                .timestamp(StrictJsonSupport.readOptionalInstant(parser, node, "timestamp"))
                .build();
    }
}
