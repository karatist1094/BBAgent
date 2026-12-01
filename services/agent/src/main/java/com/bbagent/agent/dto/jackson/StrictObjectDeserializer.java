package com.bbagent.agent.dto.jackson;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.JsonDeserializer;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public abstract class StrictObjectDeserializer<T> extends JsonDeserializer<T> {

    private final Class<T> targetType;
    private final Set<String> knownFields;

    protected StrictObjectDeserializer(Class<T> targetType, Set<String> knownFields) {
        this.targetType = targetType;
        this.knownFields = knownFields;
    }

    @Override
    public final T deserialize(JsonParser parser, DeserializationContext context) throws IOException {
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
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException;
}
