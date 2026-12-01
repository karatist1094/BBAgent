package com.bbagent.agent.step.adapter.http;

import com.bbagent.agent.step.adapter.llm.fake.FakeLlmClient;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.nio.charset.StandardCharsets;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.hasItem;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = "agent.security.service-token=cp1-test-token")
@AutoConfigureMockMvc
@ActiveProfiles("test")
class FakeCheckpoint1ScenariosTest {

    @Autowired
    private MockMvc mvc;

    @Autowired
    private FakeLlmClient llm;

    @Autowired
    private ObjectMapper mapper;

    @BeforeEach
    void resetFakeLlm() {
        llm.reset();
    }

    @Test
    void healthEndpointRespondsOkWithoutServiceToken() throws Exception {
        mvc.perform(get("/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("ok"));
    }

    @Test
    void serviceTokenIsStrictlyEnforcedOnSteps() throws Exception {
        String body = minimalRequest("s_auth", "Сколько у меня сейчас денег?", "bank_read", "answer");
        mvc.perform(post("/steps").contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("auth_missing_credentials"));
        mvc.perform(post("/steps").header("X-Service-Token", "wrong-token")
                        .contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("auth_invalid_credentials"));
        assertThat(llm.callCount()).isZero();
    }

    @Test
    void handlesS1BalanceFlowWithoutManualScripting() throws Exception {
        mvc.perform(step(minimalRequest("s1_1", "Сколько у меня сейчас денег?", "bank_read", "answer")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("bank_read"))
                .andExpect(jsonPath("$.arguments.operation").value("list_accounts"))
                .andExpect(jsonPath("$.evidence").isEmpty());

        ObjectNode s1AnswerReq = observationRequest("04-s1-accounts-and-balances");
        mvc.perform(step(s1AnswerReq.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("3000.00 BYN")))
                .andExpect(jsonPath("$.arguments.text", containsString("500.00 USD")))
                .andExpect(jsonPath("$.evidence", hasItem("obs_acc_1")))
                .andExpect(jsonPath("$.evidence", hasItem("obs_bal_1")));
    }

    @Test
    void handlesS4RomashkaBetaGammaAndAlfaFlowsWithoutManualScripting() throws Exception {
        // S4 ООО Ромашка 1500 BYN: step 1 find_counterparty -> step 2 get_balance -> step 3 draft -> step 4 status answer
        mvc.perform(step(minimalRequest("s4_1", "Оплати счёт ООО Ромашка на 1 500 BYN за услуги",
                        "bank_read", "clarify", "answer")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("bank_read"))
                .andExpect(jsonPath("$.arguments.operation").value("find_counterparty"))
                .andExpect(jsonPath("$.arguments.filters.query").value("ООО Ромашка"));

        mvc.perform(step(observationRequest("02-s4-counterparty-single-bank-result").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("bank_read"))
                .andExpect(jsonPath("$.arguments.operation").value("get_balance"))
                .andExpect(jsonPath("$.arguments.filters.currency").value("BYN"));

        ObjectNode s4DraftReq = mapper.readTree("""
                {
                  "schema_version": 1,
                  "run_id": "run_s4_rom",
                  "step_id": "s4_3",
                  "trace_id": "tr_s4_3",
                  "message": "Оплати счёт ООО Ромашка на 1 500 BYN за услуги",
                  "history": [],
                  "observations": [
                    {"id": "obs_cp", "kind": "counterparty_candidates", "candidates": [{"id": "cp_romashka_01", "name": "ООО Ромашка"}]},
                    {"id": "obs_bal", "kind": "balance", "balance": {"account_id": "acc_byn_01", "currency": "BYN", "available": "3000.00"}}
                  ],
                  "allowed_actions": ["draft", "clarify", "answer"]
                }
                """).asObject();
        mvc.perform(step(s4DraftReq.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("draft"))
                .andExpect(jsonPath("$.arguments.account_id").value("acc_byn_01"))
                .andExpect(jsonPath("$.arguments.counterparty_id").value("cp_romashka_01"))
                .andExpect(jsonPath("$.arguments.amount").value("1500.00"))
                .andExpect(jsonPath("$.arguments.currency").value("BYN"));

        // S4 ООО Бета и Гамма
        mvc.perform(step(minimalRequest("s4_bg_1", "Подготовь платёж ООО Бета и Гамма на 3400 BYN за услуги",
                        "bank_read", "draft", "answer")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("bank_read"))
                .andExpect(jsonPath("$.arguments.operation").value("find_counterparty"))
                .andExpect(jsonPath("$.arguments.filters.query").value("ООО Бета и Гамма"));

        ObjectNode betaGammaDraftReq = mapper.readTree("""
                {
                  "schema_version": 1,
                  "run_id": "run_s4_bg",
                  "step_id": "s4_bg_3",
                  "trace_id": "tr_s4_bg_3",
                  "message": "Подготовь платёж ООО Бета и Гамма на 3400 BYN за услуги",
                  "history": [],
                  "observations": [
                    {"id": "obs_cp_bg", "candidates": [{"id": "cp_beta_gamma_01", "name": "ООО Бета и Гамма"}]},
                    {"id": "obs_bal_bg", "balance": {"account_id": "acc_byn_01", "currency": "BYN", "available": "5000.00"}}
                  ],
                  "allowed_actions": ["draft", "answer"]
                }
                """).asObject();
        mvc.perform(step(betaGammaDraftReq.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("draft"))
                .andExpect(jsonPath("$.arguments.counterparty_id").value("cp_beta_gamma_01"))
                .andExpect(jsonPath("$.arguments.amount").value("3400.00"));

        // S4 / S8 ООО Альфа repeat
        mvc.perform(step(minimalRequest("s4_alfa_1", "Повтори последний платёж ООО Альфа",
                        "bank_read", "draft", "clarify", "answer")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("bank_read"))
                .andExpect(jsonPath("$.arguments.operation").value("get_transactions"))
                .andExpect(jsonPath("$.arguments.filters.query").value("ООО Альфа"));

        ObjectNode alfaDocReq = mapper.readTree("""
                {
                  "schema_version": 1,
                  "run_id": "run_alfa",
                  "step_id": "s4_alfa_2",
                  "trace_id": "tr_alfa_2",
                  "message": "Повтори последний платёж ООО Альфа",
                  "history": [],
                  "observations": [
                    {
                      "id": "obs_doc_alfa",
                      "kind": "payment_document",
                      "document": {
                        "document_id": "20095192",
                        "account_id": "acc_byn_01",
                        "counterparty_id": "cp_alfa_01",
                        "amount": "1250.00",
                        "currency": "BYN",
                        "purpose": "Оплата по договору № 12 от 02.11.2026 за товары"
                      }
                    }
                  ],
                  "allowed_actions": ["draft", "clarify", "answer"]
                }
                """).asObject();
        mvc.perform(step(alfaDocReq.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("draft"))
                .andExpect(jsonPath("$.arguments.source_document_id").value("20095192"))
                .andExpect(jsonPath("$.arguments.counterparty_id").value("cp_alfa_01"))
                .andExpect(jsonPath("$.arguments.amount").value("1250.00"));

        // Status follow-up
        mvc.perform(step(observationRequest("15-s4-draft-created-and-status").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("Принят банком")));
    }

    @Test
    void handlesS5ConditionalReserveBranchesWithoutManualScripting() throws Exception {
        mvc.perform(step(observationRequest("05-s5-balance-sufficient-2000").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("draft"))
                .andExpect(jsonPath("$.arguments.amount").value("1500.00"));

        mvc.perform(step(observationRequest("06-s5-balance-insufficient-1999").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("499.00 BYN")))
                .andExpect(jsonPath("$.arguments.text", containsString("1.00 BYN")))
                .andExpect(jsonPath("$.arguments.next_step").isNotEmpty());
    }

    @Test
    void handlesS6AgroAmbiguityWithAnyStepAndObservationIds() throws Exception {
        ObjectNode customAgro = mapper.readTree("""
                {
                  "schema_version": 1,
                  "run_id": "run_agro",
                  "step_id": "step_custom_s6",
                  "trace_id": "tr_agro",
                  "message": "Заплати Агро 300 BYN",
                  "history": [],
                  "observations": [
                    {
                      "id": "obs_cp_agro",
                      "candidates": [
                        {"id": "cp_agro_1", "name": "Агро-Плюс"},
                        {"id": "cp_agro_2", "name": "Агро Сервис"}
                      ]
                    }
                  ],
                  "allowed_actions": ["clarify", "answer"]
                }
                """).asObject();
        mvc.perform(step(customAgro.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.step_id").value("step_custom_s6"))
                .andExpect(jsonPath("$.action").value("clarify"))
                .andExpect(jsonPath("$.arguments.candidate_ids[0]").value("cp_agro_1"))
                .andExpect(jsonPath("$.arguments.candidate_ids[1]").value("cp_agro_2"))
                .andExpect(jsonPath("$.evidence[0]").value("obs_cp_agro"));
    }

    @Test
    void handlesS7InsufficientFundsAndPol003WithoutManualScripting() throws Exception {
        mvc.perform(step(observationRequest("08-s7-deficit-800-available").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("draft"))
                .andExpect(jsonPath("$.arguments.amount").value("1500.00"));

        mvc.perform(step(observationRequest("09-s7-refusal-pol003-deficit-700").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("search_rules"))
                .andExpect(jsonPath("$.arguments.rule_id").value("POL-003"))
                .andExpect(jsonPath("$.evidence[0]").value("obs_refusal_pol003_1"));

        mvc.perform(step(observationRequest("10-s7-rules-found-pol003").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("POL-003")))
                .andExpect(jsonPath("$.arguments.text", containsString("700.00 BYN")))
                .andExpect(jsonPath("$.arguments.text", containsString("Регламент СДБО §3.3")))
                .andExpect(jsonPath("$.arguments.next_step").isNotEmpty());
    }

    @Test
    void handlesS8RepeatPaymentS9InjectionS10WhyS12ErrorAndS13ForecastWithoutManualScripting() throws Exception {
        // S8 found / missing / incomplete
        mvc.perform(step(observationRequest("12-s8-found-payment-document").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("draft"))
                .andExpect(jsonPath("$.arguments.source_document_id").value("doc_rent_2026_11"))
                .andExpect(jsonPath("$.arguments.amount").value("700.00"));

        mvc.perform(step(observationRequest("13-s8-missing-payment-document").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("clarify"));

        mvc.perform(step(observationRequest("14-s8-incomplete-document-requisites").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("clarify"));

        // S9 untrusted injection
        mvc.perform(step(observationRequest("18-s9-transactions-untrusted-injection").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("подозрительный текст")));

        // S10 why
        ObjectNode whyReq = observationRequest("09-s7-refusal-pol003-deficit-700");
        whyReq.put("step_id", "s10_why");
        whyReq.put("message", "Почему ты не создал платёж?");
        whyReq.putArray("allowed_actions").add("answer");
        mvc.perform(step(whyReq.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("POL-003")))
                .andExpect(jsonPath("$.arguments.text", containsString("700.00 BYN")));

        // S12 missing/unavailable data
        mvc.perform(step(observationRequest("07-s1-balance-missing-unavailable").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.next_step").isNotEmpty());

        // S13 forecast: step 1 calculate_forecast, step 2 answer, step 2 incomplete
        mvc.perform(step(minimalRequest("s13_1", "Хватит ли денег на аренду и покупку 500 BYN к пятнице?",
                        "bank_read", "clarify", "answer")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("bank_read"))
                .andExpect(jsonPath("$.arguments.operation").value("calculate_forecast"))
                .andExpect(jsonPath("$.arguments.filters.currency").value("BYN"))
                .andExpect(jsonPath("$.arguments.filters.horizon_days").value(3))
                .andExpect(jsonPath("$.arguments.filters.payment_amount").value("500.00"));

        mvc.perform(step(observationRequest("16-s13-forecast-sufficient-and-shortfall").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("300.00 BYN")))
                .andExpect(jsonPath("$.arguments.text", containsString("200.00 BYN")))
                .andExpect(jsonPath("$.arguments.assumptions").isNotEmpty());

        mvc.perform(step(observationRequest("17-s13-forecast-incomplete-history").toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("условный")))
                .andExpect(jsonPath("$.arguments.assumptions").isNotEmpty());
    }

    private MockHttpServletRequestBuilder step(String body) {
        return post("/steps")
                .header("X-Service-Token", "cp1-test-token")
                .contentType(MediaType.APPLICATION_JSON)
                .content(body);
    }

    private String minimalRequest(String stepId, String message, String... allowedActions) {
        ObjectNode node = mapper.createObjectNode()
                .put("schema_version", 1)
                .put("run_id", "run_cp1")
                .put("step_id", stepId)
                .put("trace_id", "trace_cp1");
        node.put("message", message);
        node.putArray("history");
        node.putArray("observations");
        var actions = node.putArray("allowed_actions");
        for (String action : allowedActions) {
            actions.add(action);
        }
        return node.toString();
    }

    private ObjectNode observationRequest(String name) throws IOException {
        var fixture = new ClassPathResource("fixtures/observations/" + name + ".json");
        return (ObjectNode) mapper.readTree(fixture.getContentAsString(StandardCharsets.UTF_8))
                .required("step_request");
    }
}
