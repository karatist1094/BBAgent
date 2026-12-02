package com.bbagent.agent.step.application;

import com.bbagent.agent.step.application.port.LlmClient;
import com.bbagent.agent.step.application.port.LlmPrompt;
import com.bbagent.agent.step.application.port.LlmRawOutput;
import com.bbagent.agent.step.application.port.LlmTimeoutException;
import com.bbagent.agent.step.contract.ActionType;
import com.bbagent.agent.step.contract.AnswerArguments;
import com.bbagent.agent.step.contract.Observation;
import com.bbagent.agent.step.contract.StepRequest;
import com.bbagent.agent.step.contract.StepResponse;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;

import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;

class PublicationGateTest {

    private static final String RULE = "REQ-HUMAN-CONFIRMATION";
    private static final String TEMPLATE = RULE + " (версия 1.0). Подписание требует подтверждения пользователя."
            + " Источник: синтетический регламент.";
    private static final LlmPrompt EXECUTOR_PROMPT = new LlmPrompt("Executor", "SYNTH_SECRET_PRIVATE_CONTEXT");
    private final ObjectMapper mapper = new ObjectMapper();
    private final StepRequest request = StepRequest.builder().stepId("stage1-s2")
            .message("SYNTH_SECRET_PRIVATE_CONTEXT").allowedActions(List.of("answer"))
            .observations(List.of(Observation.builder().id("rules1").source("knowledge")
                    .rules(List.of(Map.of("rule_id", RULE, "version", "1.0",
                            "excerpt", "Подписание требует подтверждения пользователя.",
                            "source", "синтетический регламент"))).build()))
            .build();

    @Test
    void verifierReceivesOnlyCitedFactsAndApprovesBoundVersion() {
        String text = RULE + " 1.0 требует подтверждения при подписании.";
        LlmClient verifier = prompt -> {
            assertThat(prompt.contextPayload()).doesNotContain("SYNTH_SECRET_PRIVATE_CONTEXT");
            var payload = mapper.readTree(prompt.contextPayload());
            assertThat(payload.path("claim").path("c1").asText()).isEqualTo(text);
            assertThat(payload.path("facts").get(0).path("rule_id").asText()).isEqualTo(RULE);
            return output("approve", payload.path("candidate_version").asText());
        };
        assertThat(answer(new PublicationGate(mapper, verifier, PublicationGate.Mode.SELECTIVE), text)).isEqualTo(text);
    }

    @Test
    void staleVerdictTimeoutAndUnsupportedAmountsUseTemplate() {
        String text = RULE + " 1.0 разрешает подписание без подтверждения.";
        assertThat(answer(new PublicationGate(mapper, prompt -> output("approve", "stale"),
                PublicationGate.Mode.ALL), text)).isEqualTo(TEMPLATE);
        assertThat(answer(new PublicationGate(mapper, prompt -> { throw new LlmTimeoutException("test"); },
                PublicationGate.Mode.SELECTIVE), text)).isEqualTo(TEMPLATE);
        assertThat(answer(new PublicationGate(mapper, prompt -> {
                    throw new AssertionError("Invalid money must be rejected before inference");
                }, PublicationGate.Mode.ALL), RULE + " 1.0 разрешает оплату на 999.00 BYN.")).isEqualTo(TEMPLATE);
    }

    @Test
    void codeModeUsesTemplateAndSelectiveModeSkipsVerbatimClaim() {
        AtomicInteger calls = new AtomicInteger();
        LlmClient verifier = prompt -> {
            calls.incrementAndGet();
            return output("approve", mapper.readTree(prompt.contextPayload()).path("candidate_version").asText());
        };
        assertThat(answer(new PublicationGate(mapper, verifier, PublicationGate.Mode.OFF),
                RULE + " 1.0 разрешает подписание без подтверждения.")).isEqualTo(TEMPLATE);
        assertThat(answer(new PublicationGate(mapper, verifier, PublicationGate.Mode.SELECTIVE), TEMPLATE)).isEqualTo(TEMPLATE);
        assertThat(calls.get()).isZero();
        assertThat(answer(new PublicationGate(mapper, verifier, PublicationGate.Mode.ALL), TEMPLATE)).isEqualTo(TEMPLATE);
        assertThat(calls.get()).isOne();
    }

    private String answer(PublicationGate gate, String text) {
        StepResponse candidate = StepResponse.builder().stepId(request.getStepId()).action(ActionType.ANSWER)
                .arguments(AnswerArguments.builder().text(text).sources(List.of(RULE)).build()).evidence(List.of("rules1"))
                .build();
        return ((AnswerArguments) gate.check(request, candidate, EXECUTOR_PROMPT).getArguments()).getText();
    }

    private LlmRawOutput output(String verdict, String version) {
        String body = mapper.writeValueAsString(Map.of("step_id", request.getStepId(),
                "candidate_version", version, "verdict", verdict, "reasons", List.of()));
        return new LlmRawOutput(body, "synthetic-verifier", "stop", 0L, Map.of());
    }
}
