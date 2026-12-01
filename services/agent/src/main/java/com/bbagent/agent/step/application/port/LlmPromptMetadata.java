package com.bbagent.agent.step.application.port;

import java.util.List;
import java.util.Map;

public record LlmPromptMetadata(
        String runId,
        String stepId,
        String traceId,
        List<String> allowedActions,
        Map<String, String> attributes
) {

    public LlmPromptMetadata {
        allowedActions = allowedActions == null ? List.of() : List.copyOf(allowedActions);
        attributes = attributes == null ? Map.of() : Map.copyOf(attributes);
    }

    public LlmPromptMetadata(String runId, String stepId, String traceId, List<String> allowedActions) {
        this(runId, stepId, traceId, allowedActions, Map.of());
    }

    public static LlmPromptMetadata empty() {
        return new LlmPromptMetadata(null, null, null, List.of(), Map.of());
    }

    public static LlmPromptMetadata of(
            String runId,
            String stepId,
            String traceId,
            List<String> allowedActions
    ) {
        return new LlmPromptMetadata(runId, stepId, traceId, allowedActions, Map.of());
    }
}
