package com.bbagent.agent.bootstrap;

import com.bbagent.agent.step.application.StepDecisionValidator;
import com.bbagent.agent.step.application.StepService;
import com.bbagent.agent.step.application.context.PromptContextBuilder;
import com.bbagent.agent.step.application.port.LlmClient;
import jakarta.validation.Validator;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import tools.jackson.databind.ObjectMapper;

@Configuration(proxyBeanMethods = false)
class StepConfiguration {

    @Bean
    StepService stepService(PromptContextBuilder prompts, LlmClient llm, StepDecisionValidator decisions) {
        return new StepService(prompts, llm, decisions);
    }

    @Bean
    PromptContextBuilder promptContextBuilder(ObjectMapper mapper) {
        return new PromptContextBuilder(mapper);
    }

    @Bean
    StepDecisionValidator stepDecisionValidator(ObjectMapper mapper, Validator validator) {
        return new StepDecisionValidator(mapper, validator);
    }
}
