package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.Candidate;
import com.bbagent.agent.step.contract.Observation;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.exc.InvalidFormatException;
import tools.jackson.databind.node.ObjectNode;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

public final class ObservationDeserializer extends StrictObjectDeserializer<Observation> {

    private static final Set<String> KNOWN_FIELDS = Set.of(
            "id",
            "kind",
            "source",
            "candidates",
            "accounts",
            "balance",
            "transactions",
            "document",
            "draft",
            "rejection",
            "forecast",
            "rules");

    public ObservationDeserializer() {
        super(Observation.class, Set.of());
    }

    @Override
    protected Observation deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        if (node.has("candidates") && node.get("candidates").isNull()) {
            throw InvalidFormatException.from(
                    parser, "Field 'candidates' must not be null when present", null, List.class);
        }
        Map<String, Object> additional = new LinkedHashMap<>();
        for (Map.Entry<String, JsonNode> entry : node.properties()) {
            if (!KNOWN_FIELDS.contains(entry.getKey())) {
                additional.put(entry.getKey(), StrictJsonSupport.toJavaValue(entry.getValue()));
            }
        }
        return Observation.builder()
                .id(StrictJsonSupport.readOptionalString(parser, node, "id"))
                .kind(StrictJsonSupport.readOptionalString(parser, node, "kind"))
                .source(StrictJsonSupport.readOptionalString(parser, node, "source"))
                .candidates(StrictJsonSupport.readOptionalObjectList(
                        parser, context, node, "candidates", Candidate.class, Observation.class))
                .accounts(StrictJsonSupport.readOptionalMapList(parser, node, "accounts", Observation.class))
                .balance(StrictJsonSupport.readOptionalObjectMap(parser, node, "balance", Observation.class))
                .transactions(StrictJsonSupport.readOptionalMapList(parser, node, "transactions", Observation.class))
                .document(StrictJsonSupport.readOptionalObjectMap(parser, node, "document", Observation.class))
                .draft(StrictJsonSupport.readOptionalObjectMap(parser, node, "draft", Observation.class))
                .rejection(StrictJsonSupport.readOptionalObjectMap(parser, node, "rejection", Observation.class))
                .forecast(StrictJsonSupport.readOptionalObjectMap(parser, node, "forecast", Observation.class))
                .rules(StrictJsonSupport.readOptionalMapList(parser, node, "rules", Observation.class))
                .additionalFields(additional.isEmpty() ? null : Collections.unmodifiableMap(additional))
                .build();
    }
}
