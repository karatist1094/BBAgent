package com.bbagent.agent.step.contract.jackson;

import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.ValueDeserializer;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public abstract class StrictObjectDeserializer<T> extends ValueDeserializer<T> {

    private final Class<T> targetType;
    private final Set<String> knownFields;

    protected StrictObjectDeserializer(Class<T> targetType, Set<String> knownFields) {
        this.targetType = targetType;
        this.knownFields = knownFields;
    }

    @Override
    public final T deserialize(JsonParser parser, DeserializationContext context) {
        ObjectNode node = StrictJsonSupport.readObjectNode(parser, context, targetType);
        if (!knownFields.isEmpty()) {
            StrictJsonSupport.rejectUnknownFields(parser, node, targetType, knownFields);
        }
        return deserializeObject(parser, context, node);
    }

    protected Class<T> targetType() {
        return targetType;
    }

    protected abstract T deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node);
}
