package com.bbagent.agent.step.application.port;

public interface LlmClient {
    LlmRawOutput generate(LlmPrompt prompt);
}
