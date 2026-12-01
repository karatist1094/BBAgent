package com.bbagent.agent.step.adapter.llm.live;

import com.bbagent.agent.step.adapter.llm.fake.FakeLlmClient;
import com.bbagent.agent.step.application.port.LlmClient;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.ApplicationContext;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(properties = {
        "agent.llm.provider=openai-compatible",
        "agent.llm.base-url=https://llm.contour.local:8443/v1",
        "agent.llm.model=contour-test-model",
        "agent.llm.timeout-ms=15000",
        "agent.llm.allowed-hosts=llm.contour.local,localhost"
})
class LiveLlmSpringBootActivationTest {

    private final ApplicationContext applicationContext;
    private final LiveLlmProperties properties;

    @Autowired
    LiveLlmSpringBootActivationTest(
            ApplicationContext applicationContext,
            LiveLlmProperties properties
    ) {
        this.applicationContext = applicationContext;
        this.properties = properties;
    }

    @Test
    void fullSpringBootContextActivatesLiveLlmClientWithBoundConfiguration() {
        assertThat(applicationContext.getBeansOfType(LlmClient.class))
                .hasSize(1)
                .containsKey("liveLlmClient");
        assertThat(applicationContext.getBeansOfType(FakeLlmClient.class)).isEmpty();
        assertThat(applicationContext.getBean(LlmClient.class)).isInstanceOf(LiveLlmClient.class);

        assertThat(properties.getProvider()).isEqualTo("openai-compatible");
        assertThat(properties.getBaseUrl()).isEqualTo("https://llm.contour.local:8443/v1");
        assertThat(properties.getModel()).isEqualTo("contour-test-model");
        assertThat(properties.getTimeoutMs()).isEqualTo(15_000L);
        assertThat(properties.getAllowedHosts()).containsExactly("llm.contour.local", "localhost");
        assertThat(properties.getApiKey()).isEmpty();
    }
}
