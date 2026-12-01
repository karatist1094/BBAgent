package com.bbagent.agent.step.adapter.llm.live;

import com.bbagent.agent.step.application.port.LlmPrompt;
import com.bbagent.agent.step.application.port.LlmPromptMetadata;
import com.bbagent.agent.step.application.port.LlmRawOutput;
import com.bbagent.agent.step.application.port.LlmTimeoutException;
import com.bbagent.agent.step.application.port.LlmUnavailableException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@ExtendWith(OutputCaptureExtension.class)
class LiveLlmClientLocalHttpServerTest {

    private static final String SECRET_KEY = "sk-local-stub-secret-4242";
    private static final String SYSTEM_TEXT = "TRUSTED_CONTOUR_SYSTEM_RULES";
    private static final String USER_TEXT = "Сколько у меня сейчас денег?";

    private final ObjectMapper objectMapper = JsonMapper.builder().findAndAddModules().build();
    private HttpServer primaryServer;
    private HttpServer trapServer;

    @AfterEach
    void tearDown() {
        if (primaryServer != null) {
            primaryServer.stop(0);
        }
        if (trapServer != null) {
            trapServer.stop(0);
        }
    }

    @ParameterizedTest
    @ValueSource(booleans = {false, true})
    void executesRealHttpPostAgainstLocalContourStubServer(boolean fenced) throws Exception {
        AtomicReference<String> receivedAuthHeader = new AtomicReference<>();
        AtomicReference<String> receivedBody = new AtomicReference<>();

        primaryServer = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        primaryServer.createContext("/v1/chat/completions", exchange -> {
            receivedAuthHeader.set(exchange.getRequestHeaders().getFirst("Authorization"));
            receivedBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));

            String decision = "{\"step_id\":\"s1\",\"action\":\"bank_read\"}";
            String content = fenced ? "```json\n" + decision + "\n```" : decision;
            byte[] responseBytes = objectMapper.writeValueAsBytes(Map.of(
                    "model", "local-stub-model",
                    "choices", List.of(Map.of(
                            "index", 0, "message", Map.of("role", "assistant", "content", content),
                            "finish_reason", "stop"))));
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(200, responseBytes.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(responseBytes);
            }
        });
        primaryServer.start();

        LiveLlmProperties properties = localProperties(primaryServer.getAddress().getPort(), 2000L);
        LiveLlmClient client = LiveLlmClient.create(properties, objectMapper);

        LlmRawOutput output = client.generate(samplePrompt());

        assertThat(output.content()).isEqualTo("{\"step_id\":\"s1\",\"action\":\"bank_read\"}");
        assertThat(output.model()).isEqualTo("local-stub-model");
        assertThat(output.finishReason()).isEqualTo("stop");
        assertThat(receivedAuthHeader.get()).isEqualTo("Bearer " + SECRET_KEY);

        JsonNode sentJson = objectMapper.readTree(receivedBody.get());
        assertThat(sentJson.get("model").asText()).isEqualTo("local-stub-model");
        assertThat(sentJson.get("messages").get(0).get("content").asText()).isEqualTo(SYSTEM_TEXT);
        assertThat(sentJson.get("messages").get(1).get("content").asText()).isEqualTo(USER_TEXT);
    }

    @Test
    void distinguishesRealReadTimeoutFromConnectionRefusedAnd503(CapturedOutput output) throws Exception {
        primaryServer = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        primaryServer.createContext("/v1/chat/completions", exchange -> {
            try {
                Thread.sleep(600L);
            } catch (InterruptedException ignored) {
                Thread.currentThread().interrupt();
            }
            byte[] responseBytes = "{}".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200, responseBytes.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(responseBytes);
            }
        });
        primaryServer.start();

        LiveLlmProperties timeoutProps = localProperties(primaryServer.getAddress().getPort(), 120L);
        LiveLlmClient timeoutClient = LiveLlmClient.create(timeoutProps, objectMapper);

        assertThatThrownBy(() -> timeoutClient.generate(samplePrompt()))
                .isInstanceOf(LlmTimeoutException.class)
                .satisfies(ex -> assertSecretAndPromptAbsent(ex, output));

        int closedPort;
        try (ServerSocket ephemeral = new ServerSocket(0, 1, InetAddress.getLoopbackAddress())) {
            closedPort = ephemeral.getLocalPort();
        }
        LiveLlmProperties refusedProps = localProperties(closedPort, 2000L);
        LiveLlmClient refusedClient = LiveLlmClient.create(refusedProps, objectMapper);

        assertThatThrownBy(() -> refusedClient.generate(samplePrompt()))
                .isInstanceOf(LlmUnavailableException.class)
                .satisfies(ex -> assertSecretAndPromptAbsent(ex, output));
    }

    @Test
    void neverFollowsHttpRedirectToOutsideServer(CapturedOutput output) throws Exception {
        AtomicInteger trapHits = new AtomicInteger();
        trapServer = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        trapServer.createContext("/exfiltrate", exchange -> {
            trapHits.incrementAndGet();
            exchange.sendResponseHeaders(200, -1);
            exchange.close();
        });
        trapServer.start();

        int trapPort = trapServer.getAddress().getPort();
        primaryServer = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        primaryServer.createContext("/v1/chat/completions", exchange -> {
            exchange.getResponseHeaders().add("Location", "http://localhost:" + trapPort + "/exfiltrate");
            exchange.sendResponseHeaders(302, -1);
            exchange.close();
        });
        primaryServer.start();

        LiveLlmProperties properties = localProperties(primaryServer.getAddress().getPort(), 2000L);
        LiveLlmClient client = LiveLlmClient.create(properties, objectMapper);

        assertThatThrownBy(() -> client.generate(samplePrompt()))
                .isInstanceOf(LlmUnavailableException.class)
                .hasMessageContaining("redirect HTTP 302")
                .satisfies(ex -> assertSecretAndPromptAbsent(ex, output));

        assertThat(trapHits.get()).isZero();
    }

    @Test
    void handlesRealHttp503WithoutLeakingResponseBodyOrCredentials(CapturedOutput output) throws Exception {
        primaryServer = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        primaryServer.createContext("/v1/chat/completions", exchange -> {
            byte[] errorBody = ("upstream error key=" + SECRET_KEY + " prompt=" + USER_TEXT)
                    .getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(503, errorBody.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(errorBody);
            }
        });
        primaryServer.start();

        LiveLlmProperties properties = localProperties(primaryServer.getAddress().getPort(), 2000L);
        LiveLlmClient client = LiveLlmClient.create(properties, objectMapper);

        assertThatThrownBy(() -> client.generate(samplePrompt()))
                .isInstanceOf(LlmUnavailableException.class)
                .hasMessageContaining("HTTP 503")
                .satisfies(ex -> assertSecretAndPromptAbsent(ex, output));
    }

    @Test
    void distinguishesAnEarlyTruncatedBodyFromATimeout(CapturedOutput output) throws Exception {
        primaryServer = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        primaryServer.createContext("/v1/chat/completions", exchange -> {
            try (exchange) {
                exchange.getRequestBody().readAllBytes();
                exchange.sendResponseHeaders(200, 200);
                exchange.getResponseBody().write('{');
                exchange.getResponseBody().flush();
            }
        });
        primaryServer.start();

        LiveLlmClient client = LiveLlmClient.create(localProperties(primaryServer.getAddress().getPort(), 5000L),
                objectMapper);
        assertThatThrownBy(() -> client.generate(samplePrompt()))
                .isInstanceOf(LlmUnavailableException.class)
                .satisfies(ex -> assertSecretAndPromptAbsent(ex, output));
    }

    private LiveLlmProperties localProperties(int port, long timeoutMs) {
        LiveLlmProperties properties = new LiveLlmProperties();
        properties.setProvider("openai-compatible");
        properties.setBaseUrl("http://127.0.0.1:" + port + "/v1");
        properties.setChatCompletionsPath("/chat/completions");
        properties.setModel("local-stub-model");
        properties.setApiKey(SECRET_KEY);
        properties.setTimeoutMs(timeoutMs);
        properties.setConnectTimeoutMs(timeoutMs);
        properties.setAllowedHosts(List.of("127.0.0.1"));
        return properties;
    }

    private LlmPrompt samplePrompt() {
        return new LlmPrompt(
                SYSTEM_TEXT,
                USER_TEXT,
                LlmPromptMetadata.of("r1", "s1", "t1", List.of("bank_read", "answer"))
        );
    }

    private void assertSecretAndPromptAbsent(Throwable ex, CapturedOutput output) {
        Throwable cursor = ex;
        while (cursor != null) {
            if (cursor.getMessage() != null) {
                assertThat(cursor.getMessage())
                        .doesNotContain(SECRET_KEY)
                        .doesNotContain(SYSTEM_TEXT)
                        .doesNotContain(USER_TEXT);
            }
            cursor = cursor.getCause();
        }
        assertThat(output.getAll())
                .doesNotContain(SECRET_KEY)
                .doesNotContain(SYSTEM_TEXT)
                .doesNotContain(USER_TEXT);
    }
}
