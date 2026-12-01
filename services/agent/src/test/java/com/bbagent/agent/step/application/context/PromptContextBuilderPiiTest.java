package com.bbagent.agent.step.application.context;

import com.bbagent.agent.step.adapter.llm.fake.FakeLlmClient;
import com.bbagent.agent.step.adapter.llm.live.LiveLlmClient;
import com.bbagent.agent.step.adapter.llm.live.LiveLlmProperties;
import com.bbagent.agent.step.application.StepDecisionValidator;
import com.bbagent.agent.step.application.StepService;
import com.bbagent.agent.step.contract.ActionType;
import com.bbagent.agent.step.contract.AnswerArguments;
import com.bbagent.agent.step.contract.BankReadArguments;
import com.bbagent.agent.step.contract.StepRequest;
import com.bbagent.agent.step.contract.StepResponse;
import jakarta.validation.Validation;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.header;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.jsonPath;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

class PromptContextBuilderPiiTest {

    private final ObjectMapper mapper = JsonMapper.builder().build();

    @Test
    void masksIbanUsedAsAccountIdAndValidatesRestoredAccountAgainstObservations() throws Exception {
        StepRequest request = mapper.readValue("""
                {
                  "schema_version": 1, "run_id": "run_pii", "step_id": "step_pii", "trace_id": "trace_pii",
                  "message": "Уточни остаток", "history": [], "allowed_actions": ["bank_read"],
                  "observations": [{
                    "id": "obs_balance", "kind": "balance",
                    "balance": {"account_id": "BY20OLMP31350000001000000933", "available": "10.00"}
                  }]
                }
                """, StepRequest.class);
        FakeLlmClient model = new FakeLlmClient();
        model.enqueueResponse("""
                {
                  "step_id": "step_pii", "action": "bank_read",
                  "arguments": {"operation": "get_balance", "filters": {"account_id": "<IBAN_1>"}},
                  "evidence": ["obs_balance"]
                }
                """);
        StepService service = new StepService(new PromptContextBuilder(mapper, true), model,
                new StepDecisionValidator(mapper, Validation.buildDefaultValidatorFactory().getValidator()));

        BankReadArguments result = (BankReadArguments) service.decide(request).getArguments();
        assertThat(model.lastPrompt().orElseThrow().contextPayload())
                .contains("<IBAN_1>")
                .doesNotContain("BY20OLMP31350000001000000933");
        assertThat(result.getFilters().getAccountId()).isEqualTo("BY20OLMP31350000001000000933");
    }

    @Test
    void rejectsNegativePaymentBeforeCallingLiveModel() throws Exception {
        StepRequest request = mapper.readValue("""
                {
                  "schema_version": 1, "run_id": "run_pii", "step_id": "step_pii", "trace_id": "trace_pii",
                  "message": "Оплати счёт ООО Ромашка на −150 BYN за услуги", "history": [],
                  "observations": [], "allowed_actions": ["draft", "clarify"]
                }
                """, StepRequest.class);
        StepService service = new StepService(new PromptContextBuilder(mapper, true),
                prompt -> { throw new AssertionError("Invalid payment reached the model"); },
                new StepDecisionValidator(mapper, Validation.buildDefaultValidatorFactory().getValidator()));

        assertThat(service.decide(request).getAction()).isEqualTo(ActionType.CLARIFY);
    }

    @Test
    void tokenizesPromptAndDetokenizesValidatedStepServiceDecision() throws Exception {
        String requestJson = """
                {
                  "schema_version": 1,
                  "run_id": "run_pii_1",
                  "step_id": "step_pii_1",
                  "trace_id": "tr_pii_1",
                  "message": "Оплати по IBAN BY20OLMP31350000001000000933 УНП 190123456",
                  "history": [],
                  "observations": [
                    {
                      "id": "obs_cp_1",
                      "kind": "counterparty_candidates",
                      "candidates": [
                        {
                          "id": "cp_romashka_01",
                          "name": "ООО Ромашка",
                          "iban": "BY20OLMP31350000001000000933",
                          "unp": "190123456"
                        }
                      ]
                    }
                  ],
                  "allowed_actions": ["answer"]
                }
                """;
        StepRequest request = mapper.readValue(requestJson, StepRequest.class);

        PromptContextBuilder builder = new PromptContextBuilder(mapper, true);
        FakeLlmClient fakeLlm = new FakeLlmClient();
        fakeLlm.enqueueResponse("""
                {
                  "step_id": "step_pii_1",
                  "action": "answer",
                  "arguments": {
                    "text": "Найден получатель <CP_NAME_1>, IBAN <IBAN_1>, УНП <UNP_1>.",
                    "sources": ["obs_cp_1"]
                  },
                  "evidence": ["obs_cp_1"]
                }
                """);

        StepDecisionValidator validator = new StepDecisionValidator(
                mapper, Validation.buildDefaultValidatorFactory().getValidator());
        StepService stepService = new StepService(builder, fakeLlm, validator, new PiiTokenizer());

        StepResponse response = stepService.decide(request);

        String sentPayload = fakeLlm.lastPrompt().orElseThrow().contextPayload();
        assertThat(sentPayload)
                .contains("<IBAN_1>")
                .contains("<UNP_1>")
                .contains("<CP_NAME_1>")
                .contains("cp_romashka_01")
                .doesNotContain("BY20OLMP31350000001000000933")
                .doesNotContain("190123456")
                .doesNotContain("ООО Ромашка");

        AnswerArguments args = (AnswerArguments) response.getArguments();
        assertThat(args.getText())
                .isEqualTo("Найден получатель ООО Ромашка, IBAN BY20OLMP31350000001000000933, УНП 190123456.");
    }

    @Test
    void liveLlmClientClampsTemperatureSetsMaxTokensAndSendsOpenRouterHeaders() {
        LiveLlmProperties props = new LiveLlmProperties();
        props.setBaseUrl("https://openrouter.ai/api/v1");
        props.setAllowedHosts(List.of("openrouter.ai:443"));
        props.setModel("baidu/ernie-5.5-flash-preview:free");
        props.setApiKey("sk-or-test");
        props.setAllowOpenRouter(true);
        props.setTemperature(0.8);
        props.setMaxTokens(512);
        props.setHttpReferer("https://bbagent.local");
        props.setXTitle("BBAgent");

        RestClient.Builder restBuilder = RestClient.builder();
        MockRestServiceServer server = MockRestServiceServer.bindTo(restBuilder).build();
        server.expect(requestTo("https://openrouter.ai/api/v1/chat/completions"))
                .andExpect(header("HTTP-Referer", "https://bbagent.local"))
                .andExpect(header("X-Title", "BBAgent"))
                .andExpect(jsonPath("$.temperature").value(0.1))
                .andExpect(jsonPath("$.max_tokens").value(512))
                .andExpect(jsonPath("$.provider.zdr").value(true))
                .andExpect(jsonPath("$.provider.data_collection").value("deny"))
                .andRespond(withSuccess("""
                        {"id":"1","model":"baidu/ernie-5.5-flash-preview:free","choices":[{"message":{"role":"assistant","content":"{\\"ok\\":true}"},"finish_reason":"stop"}]}
                        """, MediaType.APPLICATION_JSON));

        LiveLlmClient client = new LiveLlmClient(props, restBuilder, mapper);
        PromptContextBuilder builder = new PromptContextBuilder(mapper, true);
        var prompt = builder.build(StepRequest.builder()
                .schemaVersion(1)
                .runId("r1")
                .stepId("s1")
                .traceId("t1")
                .message("Привет")
                .history(List.of())
                .observations(List.of())
                .allowedActions(List.of("answer"))
                .build());

        var output = client.generate(prompt);
        assertThat(output.content()).isEqualTo("{\"ok\":true}");
        server.verify();
    }
}
