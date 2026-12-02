package com.bbagent.agent.step.adapter.llm.live;

import com.bbagent.agent.step.application.port.LlmClient;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnMissingBean;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;

@Configuration
@EnableConfigurationProperties(LiveLlmProperties.class)
public class LiveLlmConfiguration {

    @Bean
    @ConditionalOnLiveLlm
    @ConditionalOnMissingBean(LlmClient.class)
    public LiveLlmClient liveLlmClient(
            LiveLlmProperties properties,
            ObjectProvider<ObjectMapper> objectMapperProvider,
            Environment environment
    ) {
        ObjectMapper objectMapper = objectMapperProvider.getIfAvailable(
                () -> JsonMapper.builder().findAndAddModules().build()
        );
        properties.setSyntheticSmokeProfile(environment.matchesProfiles("openrouter-smoke & !live")
                && "127.0.0.1".equals(environment.getProperty("server.address")));
        return LiveLlmClient.create(properties, objectMapper);
    }
}
