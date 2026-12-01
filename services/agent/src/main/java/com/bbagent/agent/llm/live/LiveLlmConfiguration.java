package com.bbagent.agent.llm.live;

import com.bbagent.agent.llm.LlmClient;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.json.JsonMapper;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnMissingBean;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
@EnableConfigurationProperties(LiveLlmProperties.class)
public class LiveLlmConfiguration {

    @Bean
    @ConditionalOnLiveLlm
    @ConditionalOnMissingBean(LlmClient.class)
    public LiveLlmClient liveLlmClient(
            LiveLlmProperties properties,
            ObjectProvider<ObjectMapper> objectMapperProvider
    ) {
        ObjectMapper objectMapper = objectMapperProvider.getIfAvailable(
                () -> JsonMapper.builder().findAndAddModules().build()
        );
        return LiveLlmClient.create(properties, objectMapper);
    }
}
