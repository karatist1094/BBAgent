package com.bbagent.agent.step.adapter.llm.fake;

import com.bbagent.agent.step.application.port.LlmClient;
import com.bbagent.agent.step.application.port.LlmInvalidResponseException;
import com.bbagent.agent.step.application.port.LlmPrompt;
import com.bbagent.agent.step.application.port.LlmPromptMetadata;
import com.bbagent.agent.step.application.port.LlmRawOutput;
import com.bbagent.agent.step.application.port.LlmTimeoutException;
import com.bbagent.agent.step.application.port.LlmUnavailableException;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.io.ClassPathResource;
import org.springframework.core.io.Resource;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.function.Predicate;
import java.util.function.Supplier;

@Slf4j
@Component
@ConditionalOnProperty(prefix = "agent.llm", name = "provider", havingValue = "fake")
public class FakeLlmClient implements LlmClient {

    private static final String README_AGRO_CLARIFY_JSON =
            "{\"step_id\":\"s2\",\"action\":\"clarify\",\"arguments\":{\"question\":\"Кого выбрать?\",\"candidate_ids\":[\"c1\",\"c2\"]},\"evidence\":[\"obs1\"]}";

    private final String model;
    private final String configuredDefaultResponse;
    private final Object lock = new Object();
    private final Deque<Supplier<LlmRawOutput>> scriptedQueue = new ArrayDeque<>();
    private final List<ConditionalOutcome> conditionalOutcomes = new ArrayList<>();
    private final List<LlmPrompt> recordedPrompts = new ArrayList<>();
    private Supplier<LlmRawOutput> defaultOutcome;
    private boolean strictMode;

    public FakeLlmClient() {
        this("fake-model", "");
    }

    @Autowired
    public FakeLlmClient(
            @Value("${agent.llm.model:fake-model}") String model,
            @Value("${agent.llm.fake.default-response:}") String configuredDefaultResponse
    ) {
        this.model = model == null || model.isBlank() ? "fake-model" : model;
        this.configuredDefaultResponse = configuredDefaultResponse == null ? "" : configuredDefaultResponse;
    }

    @Override
    public LlmRawOutput generate(LlmPrompt prompt) {
        Objects.requireNonNull(prompt, "prompt must not be null");
        Supplier<LlmRawOutput> selectedOutcome;
        synchronized (lock) {
            recordedPrompts.add(prompt);
            selectedOutcome = resolveOutcomeLocked(prompt);
        }
        log.debug(
                "FakeLlmClient handling prompt for stepId={}, traceId={}",
                prompt.metadata().stepId(),
                prompt.metadata().traceId()
        );
        return selectedOutcome.get();
    }

    public FakeLlmClient enqueueResponse(String content) {
        Objects.requireNonNull(content, "content must not be null");
        return enqueueOutcome(() -> buildOutput(content, "stop"));
    }

    public FakeLlmClient enqueueResponse(LlmRawOutput rawOutput) {
        Objects.requireNonNull(rawOutput, "rawOutput must not be null");
        return enqueueOutcome(() -> rawOutput);
    }

    public FakeLlmClient enqueueFixture(String classpathLocation) {
        Objects.requireNonNull(classpathLocation, "classpathLocation must not be null");
        String normalizedPath = classpathLocation.startsWith("/")
                ? classpathLocation.substring(1)
                : classpathLocation;
        return enqueueFixture(new ClassPathResource(normalizedPath));
    }

    public FakeLlmClient enqueueFixture(Resource resource) {
        Objects.requireNonNull(resource, "resource must not be null");
        try (InputStream inputStream = resource.getInputStream()) {
            String content = new String(inputStream.readAllBytes(), StandardCharsets.UTF_8);
            return enqueueResponse(content);
        } catch (IOException ex) {
            throw new IllegalStateException("Failed to read LLM fixture resource: " + resource.getDescription(), ex);
        }
    }

    public FakeLlmClient enqueueInvalidOutput(String rawMalformedContent) {
        Objects.requireNonNull(rawMalformedContent, "rawMalformedContent must not be null");
        return enqueueOutcome(() -> buildOutput(rawMalformedContent, "malformed"));
    }

    public FakeLlmClient enqueueProviderInvalidResponse(String message) {
        Objects.requireNonNull(message, "message must not be null");
        return enqueueOutcome(() -> {
            throw new LlmInvalidResponseException(message);
        });
    }

    public FakeLlmClient enqueueProviderInvalidResponse(String message, String field, String reason) {
        Objects.requireNonNull(message, "message must not be null");
        return enqueueOutcome(() -> {
            throw new LlmInvalidResponseException(message, field, reason);
        });
    }

    public FakeLlmClient enqueueUnavailable() {
        return enqueueUnavailable("Simulated LLM provider unavailability");
    }

    public FakeLlmClient enqueueUnavailable(String message) {
        Objects.requireNonNull(message, "message must not be null");
        return enqueueOutcome(() -> {
            throw new LlmUnavailableException(message);
        });
    }

    public FakeLlmClient enqueueTimeout() {
        return enqueueTimeout("Simulated LLM provider timeout");
    }

    public FakeLlmClient enqueueTimeout(String message) {
        Objects.requireNonNull(message, "message must not be null");
        return enqueueOutcome(() -> {
            throw new LlmTimeoutException(message);
        });
    }

    public FakeLlmClient enqueueOutcome(Supplier<LlmRawOutput> outcome) {
        Objects.requireNonNull(outcome, "outcome must not be null");
        synchronized (lock) {
            scriptedQueue.addLast(outcome);
        }
        return this;
    }

    public FakeLlmClient whenStepId(String stepId, String content) {
        Objects.requireNonNull(stepId, "stepId must not be null");
        Objects.requireNonNull(content, "content must not be null");
        return whenStepId(stepId, () -> buildOutput(content, "stop"));
    }

    public FakeLlmClient whenStepId(String stepId, Supplier<LlmRawOutput> outcome) {
        Objects.requireNonNull(stepId, "stepId must not be null");
        return whenPrompt(prompt -> stepId.equals(prompt.metadata().stepId()), outcome);
    }

    public FakeLlmClient whenPrompt(Predicate<LlmPrompt> matcher, String content) {
        Objects.requireNonNull(matcher, "matcher must not be null");
        Objects.requireNonNull(content, "content must not be null");
        return whenPrompt(matcher, () -> buildOutput(content, "stop"));
    }

    public FakeLlmClient whenPrompt(Predicate<LlmPrompt> matcher, Supplier<LlmRawOutput> outcome) {
        Objects.requireNonNull(matcher, "matcher must not be null");
        Objects.requireNonNull(outcome, "outcome must not be null");
        synchronized (lock) {
            conditionalOutcomes.add(new ConditionalOutcome(matcher, outcome));
        }
        return this;
    }

    public FakeLlmClient setDefaultResponse(String content) {
        Objects.requireNonNull(content, "content must not be null");
        return setDefaultOutcome(() -> buildOutput(content, "stop"));
    }

    public FakeLlmClient setDefaultOutcome(Supplier<LlmRawOutput> outcome) {
        synchronized (lock) {
            this.defaultOutcome = outcome;
        }
        return this;
    }

    public FakeLlmClient setStrictMode(boolean strictMode) {
        synchronized (lock) {
            this.strictMode = strictMode;
        }
        return this;
    }

    public Optional<LlmPrompt> lastPrompt() {
        synchronized (lock) {
            if (recordedPrompts.isEmpty()) {
                return Optional.empty();
            }
            return Optional.of(recordedPrompts.get(recordedPrompts.size() - 1));
        }
    }

    public List<LlmPrompt> recordedPrompts() {
        synchronized (lock) {
            return List.copyOf(recordedPrompts);
        }
    }

    public int callCount() {
        synchronized (lock) {
            return recordedPrompts.size();
        }
    }

    public FakeLlmClient clearRecordedPrompts() {
        synchronized (lock) {
            recordedPrompts.clear();
        }
        return this;
    }

    public FakeLlmClient reset() {
        synchronized (lock) {
            scriptedQueue.clear();
            conditionalOutcomes.clear();
            recordedPrompts.clear();
            defaultOutcome = null;
            strictMode = false;
        }
        return this;
    }

    private Supplier<LlmRawOutput> resolveOutcomeLocked(LlmPrompt prompt) {
        if (!scriptedQueue.isEmpty()) {
            return scriptedQueue.removeFirst();
        }
        for (ConditionalOutcome rule : conditionalOutcomes) {
            if (rule.matcher().test(prompt)) {
                return rule.outcome();
            }
        }
        if (defaultOutcome != null) {
            return defaultOutcome;
        }
        if (!strictMode && !configuredDefaultResponse.isBlank()) {
            return () -> buildOutput(configuredDefaultResponse, "stop");
        }
        if (!strictMode && isReadmeAgroPrompt(prompt)) {
            return () -> buildOutput(README_AGRO_CLARIFY_JSON, "stop");
        }
        if (!strictMode) {
            Optional<String> scenarioResponse = FakeScenarioResolver.resolve(prompt);
            if (scenarioResponse.isPresent()) {
                String json = scenarioResponse.get();
                return () -> buildOutput(json, "stop");
            }
        }
        throw new IllegalStateException(
                "No scripted response configured in FakeLlmClient for stepId=" + prompt.metadata().stepId()
        );
    }

    private boolean isReadmeAgroPrompt(LlmPrompt prompt) {
        LlmPromptMetadata metadata = prompt.metadata();
        if (!"s2".equals(metadata.stepId())) {
            return false;
        }
        if (!metadata.allowedActions().contains("clarify")) {
            return false;
        }
        String payload = prompt.contextPayload();
        return payload.contains("Агро")
                && payload.contains("obs1")
                && payload.contains("c1")
                && payload.contains("c2");
    }

    private LlmRawOutput buildOutput(String content, String finishReason) {
        return new LlmRawOutput(
                content,
                model,
                finishReason,
                0L,
                Map.of("provider", "fake")
        );
    }

    private record ConditionalOutcome(Predicate<LlmPrompt> matcher, Supplier<LlmRawOutput> outcome) {
    }
}
