package com.bbagent.agent.llm;

public interface LlmClient {

    LlmRawOutput generate(LlmPrompt prompt);
}
