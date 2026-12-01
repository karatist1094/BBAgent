package com.bbagent.agent.llm.live;

import com.bbagent.agent.llm.LlmUnavailableException;
import org.junit.jupiter.api.Test;

import java.net.URI;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ContourAllowlistValidatorTest {

    private final ContourAllowlistValidator validator = new ContourAllowlistValidator();

    @Test
    void resolvesAllowedHostWithTrailingSlashAndDefaultPath() {
        LiveLlmProperties properties = new LiveLlmProperties();
        properties.setBaseUrl("http://localhost:11434/v1/");
        properties.setChatCompletionsPath("/chat/completions");
        properties.setAllowedHosts(List.of("localhost", "127.0.0.1"));

        URI resolved = validator.validateAndResolve(properties);

        assertThat(resolved.toString()).isEqualTo("http://localhost:11434/v1/chat/completions");
        assertThat(validator.safeEndpointSummary(resolved)).isEqualTo("http://localhost:11434/v1/chat/completions");
    }

    @Test
    void supportsCaseInsensitiveHostAndIpv6Literals() {
        LiveLlmProperties properties = new LiveLlmProperties();
        properties.setBaseUrl("HTTPS://LLM.CONTOUR.INTERNAL:8443/gateway");
        properties.setChatCompletionsPath("v1/chat/completions");
        properties.setAllowedHosts(List.of("llm.contour.internal"));

        URI resolved = validator.validateAndResolve(properties);
        assertThat(resolved.toString()).isEqualTo("HTTPS://LLM.CONTOUR.INTERNAL:8443/gateway/v1/chat/completions");

        LiveLlmProperties ipv6Properties = new LiveLlmProperties();
        ipv6Properties.setBaseUrl("http://[::1]:11434/v1");
        ipv6Properties.setChatCompletionsPath("/chat/completions");
        ipv6Properties.setAllowedHosts(List.of("[::1]:11434"));

        URI ipv6Resolved = validator.validateAndResolve(ipv6Properties);
        assertThat(ipv6Resolved.toString()).isEqualTo("http://[::1]:11434/v1/chat/completions");
    }

    @Test
    void enforcesHostAndPortWhenAllowlistIncludesPort() {
        LiveLlmProperties properties = new LiveLlmProperties();
        properties.setBaseUrl("http://localhost:11434/v1");
        properties.setAllowedHosts(List.of("localhost:11434"));

        assertThat(validator.validateAndResolve(properties).toString())
                .isEqualTo("http://localhost:11434/v1/chat/completions");

        properties.setBaseUrl("http://localhost:9999/v1");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);
    }

    @Test
    void rejectsDisallowedExternalAndLookalikeHosts() {
        LiveLlmProperties properties = new LiveLlmProperties();
        properties.setAllowedHosts(List.of("localhost", "127.0.0.1"));

        properties.setBaseUrl("https://api.openai.com/v1");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class)
                .hasMessageContaining("allowed-hosts");

        properties.setBaseUrl("http://127.0.0.1.nip.io/v1");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);
    }

    @Test
    void failsClosedWhenAllowlistEmptyOrContainsWildcards() {
        LiveLlmProperties properties = new LiveLlmProperties();
        properties.setBaseUrl("http://localhost:11434/v1");

        properties.setAllowedHosts(List.of());
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);

        properties.setAllowedHosts(List.of("*"));
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);

        properties.setAllowedHosts(List.of("*.contour.internal"));
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);
    }

    @Test
    void rejectsUserinfoFragmentDisallowedSchemeMetadataIpAndPathInjection() {
        LiveLlmProperties properties = new LiveLlmProperties();
        properties.setAllowedHosts(List.of("localhost", "169.254.169.254"));

        properties.setBaseUrl("http://localhost@evil.com/v1");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);

        properties.setBaseUrl("file:///etc/passwd");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);

        properties.setBaseUrl("http://169.254.169.254/latest/meta-data");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);

        properties.setBaseUrl("http://localhost:11434/v1#frag");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);

        properties.setBaseUrl("http://localhost:11434/v1");
        properties.setChatCompletionsPath("https://evil.com/steal");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);

        properties.setChatCompletionsPath("//evil.com/steal");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);

        properties.setChatCompletionsPath("@evil.com/steal");
        assertThatThrownBy(() -> validator.validateAndResolve(properties))
                .isInstanceOf(LlmUnavailableException.class);
    }

    @Test
    void safeEndpointSummaryStripsQueryParameters() {
        URI uriWithQuery = URI.create("https://llm.contour.local:8443/openai/chat/completions?api-version=2024-02-01");
        assertThat(validator.safeEndpointSummary(uriWithQuery))
                .isEqualTo("https://llm.contour.local:8443/openai/chat/completions");
    }
}
