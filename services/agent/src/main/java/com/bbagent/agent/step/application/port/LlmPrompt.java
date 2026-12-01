package com.bbagent.agent.step.application.port;

import java.util.Objects;

public record LlmPrompt(
        String systemInstructions,
        String contextPayload,
        LlmPromptMetadata metadata
) {

    public LlmPrompt {
        Objects.requireNonNull(systemInstructions, "systemInstructions must not be null");
        if (systemInstructions.isBlank()) {
            throw new IllegalArgumentException("systemInstructions must not be blank");
        }
        Objects.requireNonNull(contextPayload, "contextPayload must not be null");
        metadata = metadata == null ? LlmPromptMetadata.empty() : metadata;
    }

    public LlmPrompt(String systemInstructions, String contextPayload) {
        this(systemInstructions, contextPayload, LlmPromptMetadata.empty());
    }

    public static LlmPrompt of(
            String systemInstructions,
            String contextPayload,
            LlmPromptMetadata metadata
    ) {
        return new LlmPrompt(systemInstructions, contextPayload, metadata);
    }

    @Override
    public String toString() {
        return "LlmPrompt[systemInstructionsLength=" + systemInstructions.length()
                + ", contextPayloadLength=" + contextPayload.length()
                + ", metadata=" + metadata
                + "]";
    }
}
