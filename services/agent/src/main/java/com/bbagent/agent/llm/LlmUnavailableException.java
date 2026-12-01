package com.bbagent.agent.llm;

public class LlmUnavailableException extends LlmException {

    public LlmUnavailableException(String message) {
        super(message);
    }

    public LlmUnavailableException(String message, Throwable cause) {
        super(message, cause);
    }
}
