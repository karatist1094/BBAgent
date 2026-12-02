package com.bbagent.agent.step.adapter.llm.live;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;

import java.util.List;
import java.util.Map;

final class OpenAiChatProtocol {

    private OpenAiChatProtocol() {
    }

    @JsonInclude(JsonInclude.Include.NON_NULL)
    record ChatCompletionRequest(
            String model,
            List<ChatMessage> messages,
            double temperature,
            @JsonProperty("max_tokens") Integer maxTokens,
            boolean stream,
            @JsonProperty("response_format") ResponseFormat responseFormat,
            ProviderPolicy provider
    ) {
    }

    @JsonInclude(JsonInclude.Include.NON_NULL)
    record ProviderPolicy(boolean zdr, @JsonProperty("data_collection") String dataCollection,
                          @JsonProperty("require_parameters") Boolean requireParameters) {
    }

    @JsonInclude(JsonInclude.Include.NON_NULL)
    record ResponseFormat(String type, @JsonProperty("json_schema") JsonSchema jsonSchema) {
    }

    record JsonSchema(String name, Map<String, Object> schema) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record ChatMessage(String role, String content) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record ChatCompletionResponse(
            String id,
            String model,
            List<ChatChoice> choices
    ) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record ChatChoice(
            ChatMessage message,
            @JsonProperty("finish_reason") String finishReason
    ) {
    }
}
