package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.Candidate;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

public final class CandidateDeserializer extends StrictObjectDeserializer<Candidate> {

    private static final Set<String> KNOWN_FIELDS = Set.of(
            "id",
            "name",
            "unp",
            "iban",
            "is_known",
            "score");

    public CandidateDeserializer() {
        super(Candidate.class, Set.of());
    }

    @Override
    protected Candidate deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        Map<String, Object> additional = new LinkedHashMap<>();
        for (Map.Entry<String, JsonNode> entry : node.properties()) {
            if (!KNOWN_FIELDS.contains(entry.getKey())) {
                additional.put(entry.getKey(), StrictJsonSupport.toJavaValue(entry.getValue()));
            }
        }
        return Candidate.builder()
                .id(StrictJsonSupport.readOptionalString(parser, node, "id"))
                .name(StrictJsonSupport.readOptionalString(parser, node, "name"))
                .unp(StrictJsonSupport.readOptionalString(parser, node, "unp"))
                .iban(StrictJsonSupport.readOptionalString(parser, node, "iban"))
                .isKnown(StrictJsonSupport.readOptionalBoolean(parser, node, "is_known"))
                .score(StrictJsonSupport.readOptionalBigDecimal(parser, node, "score"))
                .additionalFields(additional.isEmpty() ? null : Collections.unmodifiableMap(additional))
                .build();
    }
}
