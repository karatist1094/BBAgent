package com.bbagent.agent.step.application.port;

import java.util.Map;
import java.util.Objects;

public record LlmRawOutput(
        String content,
        String model,
        String finishReason,
        long latencyMs,
        Map<String, String> metadata
) {

    public LlmRawOutput {
        Objects.requireNonNull(content, "content must not be null");
        if (latencyMs < 0) {
            throw new IllegalArgumentException("latencyMs must not be negative");
        }
        metadata = metadata == null ? Map.of() : Map.copyOf(metadata);
    }

    public LlmRawOutput(String content) {
        this(content, null, null, 0L, Map.of());
    }

    public static LlmRawOutput of(String content) {
        return new LlmRawOutput(content);
    }

    public static LlmRawOutput of(String content, String model) {
        return new LlmRawOutput(content, model, "stop", 0L, Map.of());
    }

    @Override
    public String toString() {
        return "LlmRawOutput[contentLength=" + content.length()
                + ", model=" + model
                + ", finishReason=" + finishReason
                + ", latencyMs=" + latencyMs
                + ", metadata=" + metadata
                + "]";
    }
}
