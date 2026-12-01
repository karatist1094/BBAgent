package com.bbagent.agent.context;

import com.bbagent.agent.dto.HistoryItem;
import com.bbagent.agent.dto.Observation;
import com.bbagent.agent.dto.StepRequest;
import com.bbagent.agent.llm.LlmPrompt;
import com.bbagent.agent.llm.LlmPromptMetadata;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.regex.Pattern;

@Component
public final class PromptContextBuilder {

    private static final Pattern UNTRUSTED_OPEN_TAG_PATTERN = Pattern.compile(
            "(?i)<(untrusted_|user_message|step_context|system)"
    );

    private final ObjectMapper objectMapper;
    private final SecretScrubber secretScrubber;

    public PromptContextBuilder() {
        this(defaultObjectMapper(), new SecretScrubber());
    }

    @Autowired
    public PromptContextBuilder(ObjectMapper objectMapper) {
        this(copyAndConfigure(objectMapper), new SecretScrubber());
    }

    PromptContextBuilder(ObjectMapper objectMapper, SecretScrubber secretScrubber) {
        this.objectMapper = copyAndConfigure(Objects.requireNonNull(objectMapper, "objectMapper must not be null"));
        this.secretScrubber = Objects.requireNonNull(secretScrubber, "secretScrubber must not be null");
    }

    public LlmPrompt build(StepRequest request) {
        Objects.requireNonNull(request, "request must not be null");

        List<String> allowedActions = copyNonNullStrings(request.getAllowedActions());
        List<HistoryItem> history = request.getHistory() == null ? List.of() : request.getHistory();
        List<Observation> observations = request.getObservations() == null ? List.of() : request.getObservations();
        List<String> observationIds = extractObservationIds(observations);

        String stepContextJson = serializeJsonSafely(buildStepContextNode(request, allowedActions, observationIds));
        String sanitizedMessage = escapePlainTextBreakouts(
                secretScrubber.scrubText(request.getMessage() == null ? "" : request.getMessage())
        );
        String historyJson = serializeJsonSafely(scrubItemsToArray(history));
        String observationsJson = serializeJsonSafely(scrubItemsToArray(observations));

        String contextPayload = """
                <step_context>
                %s
                </step_context>
                <user_message untrusted="true">
                %s
                </user_message>
                <untrusted_history>
                %s
                </untrusted_history>
                <untrusted_observations>
                %s
                </untrusted_observations>""".formatted(
                stepContextJson,
                sanitizedMessage,
                historyJson,
                observationsJson
        );

        Map<String, String> attributes = new LinkedHashMap<>();
        attributes.put("schema_version", String.valueOf(request.getSchemaVersion()));
        attributes.put("history_count", String.valueOf(countNonNull(history)));
        attributes.put("observation_count", String.valueOf(countNonNull(observations)));

        LlmPromptMetadata metadata = new LlmPromptMetadata(
                request.getRunId(),
                request.getStepId(),
                request.getTraceId(),
                allowedActions,
                Collections.unmodifiableMap(attributes)
        );

        return LlmPrompt.of(DialogInstructions.SYSTEM_INSTRUCTIONS, contextPayload, metadata);
    }

    private ObjectNode buildStepContextNode(
            StepRequest request,
            List<String> allowedActions,
            List<String> observationIds
    ) {
        ObjectNode root = JsonNodeFactory.instance.objectNode();
        putTextOrNull(root, "run_id", request.getRunId());
        putTextOrNull(root, "step_id", request.getStepId());
        putTextOrNull(root, "trace_id", request.getTraceId());
        root.set("allowed_actions", toStringArrayNode(allowedActions));
        root.set("available_observation_ids", toStringArrayNode(observationIds));
        return root;
    }

    private void putTextOrNull(ObjectNode node, String field, String value) {
        if (value == null) {
            node.putNull(field);
        } else {
            node.put(field, secretScrubber.scrubText(value));
        }
    }

    private ArrayNode toStringArrayNode(List<String> values) {
        ArrayNode array = JsonNodeFactory.instance.arrayNode(values.size());
        for (String value : values) {
            array.add(secretScrubber.scrubText(value));
        }
        return array;
    }

    private ArrayNode scrubItemsToArray(List<?> items) {
        ArrayNode array = JsonNodeFactory.instance.arrayNode(items.size());
        for (Object item : items) {
            if (item != null) {
                JsonNode tree = objectMapper.valueToTree(item);
                array.add(secretScrubber.scrubNode(tree));
            }
        }
        return array;
    }

    private List<String> copyNonNullStrings(List<String> values) {
        if (values == null || values.isEmpty()) {
            return List.of();
        }
        List<String> copy = new ArrayList<>(values.size());
        for (String value : values) {
            if (value != null) {
                copy.add(value);
            }
        }
        return Collections.unmodifiableList(copy);
    }

    private List<String> extractObservationIds(List<Observation> observations) {
        List<String> ids = new ArrayList<>(observations.size());
        for (Observation observation : observations) {
            if (observation != null && observation.getId() != null) {
                ids.add(observation.getId());
            }
        }
        return Collections.unmodifiableList(ids);
    }

    private int countNonNull(List<?> items) {
        int count = 0;
        for (Object item : items) {
            if (item != null) {
                count++;
            }
        }
        return count;
    }

    private String serializeJsonSafely(JsonNode node) {
        try {
            String json = objectMapper.writeValueAsString(node);
            return escapeJsonTagBreakouts(json);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Failed to serialize prompt context JSON", ex);
        }
    }

    private String escapeJsonTagBreakouts(String json) {
        String escaped = json.replace("</", "\\u003c/");
        return UNTRUSTED_OPEN_TAG_PATTERN.matcher(escaped).replaceAll("\\\\u003c$1");
    }

    private String escapePlainTextBreakouts(String text) {
        String escaped = text.replace("</", "< /");
        return UNTRUSTED_OPEN_TAG_PATTERN.matcher(escaped).replaceAll("< $1");
    }

    private static ObjectMapper defaultObjectMapper() {
        return new ObjectMapper()
                .findAndRegisterModules()
                .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS);
    }

    private static ObjectMapper copyAndConfigure(ObjectMapper source) {
        return source.copy().disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS);
    }
}
