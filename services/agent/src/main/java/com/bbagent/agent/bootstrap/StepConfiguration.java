package com.bbagent.agent.bootstrap;

import com.bbagent.agent.step.application.StepDecisionValidator;
import com.bbagent.agent.step.application.StepService;
import com.bbagent.agent.step.application.context.PiiTokenizer;
import com.bbagent.agent.step.application.context.PromptContextBuilder;
import com.bbagent.agent.step.application.port.LlmClient;
import jakarta.validation.Validator;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import tools.jackson.databind.ObjectMapper;

@Configuration(proxyBeanMethods = false)
class StepConfiguration {

    @Bean
    PiiTokenizer piiTokenizer() {
        return new PiiTokenizer();
    }

    @Bean
    StepService stepService(
            PromptContextBuilder prompts,
            LlmClient llm,
            StepDecisionValidator decisions,
            PiiTokenizer piiTokenizer
    ) {
        return new StepService(prompts, llm, decisions, piiTokenizer);
    }

    @Bean
    PromptContextBuilder promptContextBuilder(
            ObjectMapper mapper,
            @Value("${agent.llm.provider:openai-compatible}") String provider
    ) {
        return new PromptContextBuilder(mapper, !"fake".equalsIgnoreCase(provider.trim()));
    }

    @Bean
    StepDecisionValidator stepDecisionValidator(ObjectMapper mapper, Validator validator) {
        return new StepDecisionValidator(mapper, validator);
    }
}
