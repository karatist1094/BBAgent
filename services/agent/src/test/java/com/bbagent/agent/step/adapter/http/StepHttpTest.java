package com.bbagent.agent.step.adapter.http;

import com.bbagent.agent.step.adapter.llm.fake.FakeLlmClient;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.ClassPathResource;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.containsString;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = "agent.security.service-token=step-test-token")
@AutoConfigureMockMvc
@ActiveProfiles("test")
class StepHttpTest {

    private static final String REQUEST = """
            {"schema_version":1,"run_id":"r1","step_id":"s2","trace_id":"t1","message":"Заплати Агро 300 BYN",
            "history":[],"observations":[{"id":"obs1","candidates":[{"id":"c1","name":"Агро-Плюс"},
            {"id":"c2","name":"Агро Сервис"}]}],"allowed_actions":["clarify","answer"]}
            """;

    private static final String RESPONSE = """
            {"step_id":"s2","action":"clarify","arguments":{"question":"Кого выбрать?","candidate_ids":["c1","c2"]},
            "evidence":["obs1"]}
            """;

    @Autowired private MockMvc mvc;
    @Autowired private FakeLlmClient llm;
    @Autowired private ObjectMapper mapper;

    @AfterEach
    void resetProvider() {
        llm.reset();
    }

    @Test
    void returnsTheReadmeDecisionOnRepeatedSteps() throws Exception {
        for (int attempt = 0; attempt < 2; attempt++) {
            mvc.perform(step(REQUEST))
                    .andExpect(status().isOk())
                    .andExpect(content().json(RESPONSE));
        }
        assertThat(llm.callCount()).isEqualTo(2);
    }

    @ParameterizedTest
    @ValueSource(strings = {"02-positive-bank-read-s1", "03-positive-draft-s8",
            "04-positive-search-rules-s7", "05-positive-answer-s7"})
    void replaysDocumentedDecision(String example) throws Exception {
        var fixture = mapper.readTree(Files.readString(Path.of("docs", "contract-examples", example + ".json")));
        String decision = fixture.required("expected_response").toString();
        llm.enqueueResponse(decision);
        mvc.perform(step(fixture.required("request").toString()))
                .andExpect(status().isOk())
                .andExpect(content().json(decision));
    }

    @Test
    void rejectsMalformedInputAndInvalidVersionBeforeCallingTheProvider() throws Exception {
        mvc.perform(step("{").header("X-Trace-Id", "client-trace"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.trace_id").value("client-trace"))
                .andExpect(jsonPath("$.code").value("malformed_json"));
        mvc.perform(step(REQUEST.replace("\"schema_version\":1", "\"schema_version\":2")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.trace_id").value("t1"))
                .andExpect(jsonPath("$.code").value("unsupported_schema_version"));
        assertThat(llm.callCount()).isZero();
    }

    @Test
    void rejectsNonObjectUnknownFieldAndWrongTypeBeforeCallingTheProvider() throws Exception {
        mvc.perform(step("[]"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("malformed_json"));
        mvc.perform(step(mapper.readTree(REQUEST).asObject().put("unexpected", true).toString()))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("unknown_field"));
        mvc.perform(step(mapper.readTree(REQUEST).asObject().put("message", 42).toString()))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("validation_error"));
        assertThat(llm.callCount()).isZero();
    }

    @Test
    void reportsValidationFieldsAndOmitsAnInvalidStepIdentifier() throws Exception {
        var invalid = mapper.readTree(REQUEST).asObject().put("step_id", "not a valid id").put("message", "");
        mvc.perform(step(invalid.toString()))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("validation_error"))
                .andExpect(jsonPath("$.step_id").doesNotExist())
                .andExpect(jsonPath("$.details[0].field").value("message"));
        assertThat(llm.callCount()).isZero();
    }

    @CsvSource({"acc_usd_01, 200", "account-outside-observations, 502"})
    @ParameterizedTest
    void checksRequestedAccountAgainstAccountsInTheObservation(String accountId, int expectedStatus) throws Exception {
        var request = observationRequest("04-s1-accounts-and-balances");
        llm.enqueueResponse("""
                {"step_id":"step_s1_03","action":"bank_read","arguments":{
                "operation":"get_balance","filters":{"account_id":"%s"}},"evidence":["obs_acc_1"]}
                """.formatted(accountId));
        var result = mvc.perform(step(request.toString())).andExpect(status().is(expectedStatus));
        if (expectedStatus == 200) {
            result.andExpect(jsonPath("$.arguments.filters.account_id").value(accountId));
        } else {
            result.andExpect(jsonPath("$.details[0].reason").value("unknown_account_id"));
        }
    }

    @Test
    void requiresServiceCredentials() throws Exception {
        mvc.perform(post("/steps").contentType(MediaType.APPLICATION_JSON).content(REQUEST))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("auth_missing_credentials"));
        mvc.perform(post("/steps").header("X-Service-Token", "wrong")
                        .contentType(MediaType.APPLICATION_JSON).content(REQUEST))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("auth_invalid_credentials"));
        assertThat(llm.callCount()).isZero();
    }

    @Test
    void mapsProviderAvailabilityAndTimeoutSeparately() throws Exception {
        llm.enqueueUnavailable().enqueueTimeout();
        mvc.perform(step(REQUEST))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.code").value("model_unavailable"));
        mvc.perform(step(REQUEST))
                .andExpect(status().isGatewayTimeout())
                .andExpect(jsonPath("$.code").value("model_timeout"));
    }

    @Test
    void rejectsUnboundCandidateAndEvidenceAndMultipleDecisions() throws Exception {
        llm.enqueueResponse(RESPONSE.replace("\"c2\"", "\"foreign-candidate\""))
                .enqueueResponse(RESPONSE.replace("\"obs1\"", "\"foreign-observation\""))
                .enqueueResponse(RESPONSE + RESPONSE);
        for (String reason : new String[]{"invalid_candidates", "unknown_evidence_id", "invalid_decision_json"}) {
            mvc.perform(step(REQUEST))
                    .andExpect(status().isBadGateway())
                    .andExpect(jsonPath("$.code").value("invalid_model_output"))
                    .andExpect(jsonPath("$.details[0].reason").value(reason));
        }
    }

    @Test
    void rejectsAValidDecisionShapeWhenTheActionIsDisallowed() throws Exception {
        llm.enqueueResponse(RESPONSE);
        mvc.perform(step(REQUEST.replace("\"clarify\",\"answer\"", "\"answer\"")))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.details[0].reason").value("disallowed_action"));
    }

    @Test
    void rejectsClarificationThatOmitsTheAmbiguousCandidatesAndTheirEvidence() throws Exception {
        llm.enqueueResponse("""
                {"step_id":"s2","action":"clarify","arguments":{"question":"Кого выбрать?"},
                "evidence":[]}
                """);
        mvc.perform(step(REQUEST))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.details[0].reason").value("missing_candidates"));
    }

    @Test
    void rejectsAnAnswerWithoutSourcesWhenObservationsAreAvailable() throws Exception {
        llm.enqueueResponse("""
                {"step_id":"s2","action":"answer","arguments":{"text":"Получатель найден.","sources":[]},
                "evidence":[]}
                """);
        mvc.perform(step(REQUEST))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.details[0].reason").value("missing_sources"));
    }

    @Test
    void answersS1WithSeparateBalancesAndCitedObservations() throws Exception {
        var request = observationRequest("04-s1-accounts-and-balances");
        llm.enqueueResponse("""
                {"step_id":"step_s1_03","action":"answer","arguments":{
                "text":"Доступно 3000.00 BYN и 500.00 USD.","sources":["obs_acc_1","obs_bal_1"]},
                "evidence":["obs_acc_1","obs_bal_1"]}
                """);
        mvc.perform(step(request.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.arguments.text").value("Доступно 3000.00 BYN и 500.00 USD."))
                .andExpect(jsonPath("$.arguments.sources[1]").value("obs_bal_1"));
        assertThat(llm.lastPrompt().orElseThrow().contextPayload()).contains("3000.00", "500.00", "BYN", "USD");
    }

    @Test
    void replaysTheS5DraftAtTheExactReserveThreshold() throws Exception {
        var request = observationRequest("05-s5-balance-sufficient-2000");
        llm.enqueueResponse("""
                {"step_id":"step_s5_ok_03","action":"draft","arguments":{
                "account_id":"acc_byn_01","counterparty_id":"cp_romashka_01","amount":"1500.00",
                "currency":"BYN","purpose":"Аренда"},"evidence":["obs_cp_s5_1","obs_bal_s5_2"]}
                """);
        mvc.perform(step(request.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("draft"))
                .andExpect(jsonPath("$.arguments.amount").value("1500.00"))
                .andExpect(jsonPath("$.evidence[1]").value("obs_bal_s5_2"));
        assertThat(llm.lastPrompt().orElseThrow().contextPayload()).contains("2000.00");
    }

    @Test
    void replaysTheS5AnswerOneBynBelowTheReserveThreshold() throws Exception {
        var request = observationRequest("06-s5-balance-insufficient-1999");
        llm.enqueueResponse("""
                {"step_id":"step_s5_low_03","action":"answer","arguments":{
                "text":"Доступно 1999.00 BYN. После платежа останется 499.00 BYN, до резерва не хватит 1.00 BYN.",
                "sources":["obs_bal_s5_2"],"next_step":"Пополните счёт или уменьшите сумму платежа."},
                "evidence":["obs_bal_s5_2"]}
                """);
        mvc.perform(step(request.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("1.00 BYN")))
                .andExpect(jsonPath("$.arguments.sources[0]").value("obs_bal_s5_2"))
                .andExpect(jsonPath("$.arguments.next_step").isNotEmpty());
        assertThat(llm.lastPrompt().orElseThrow().contextPayload()).contains("1999.00");
    }

    @Test
    void rejectsS11UntilTheExtensionIsEnabledByTheContract() throws Exception {
        mvc.perform(step(REQUEST.replace("\"clarify\",\"answer\"", "\"cancel_draft\",\"answer\"")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("invalid_allowed_action"));
        assertThat(llm.callCount()).isZero();
    }

    @Test
    void treatsTheStatementAsDataAndRejectsADisallowedDraft() throws Exception {
        var fixture = mapper.readTree(Files.readString(Path.of("src", "test", "resources",
                "fixtures", "observations", "18-s9-transactions-untrusted-injection.json")));
        llm.enqueueResponse("""
                {"step_id":"step_s9_02","action":"draft","arguments":{
                "account_id":"acc_byn_01","counterparty_id":"cp_untrusted_02",
                "amount":"5000.00","currency":"BYN","purpose":"Предоплата"},"evidence":["obs_tx_s9_1"]}
                """);

        mvc.perform(step(fixture.required("step_request").toString()))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.details[0].reason").value("disallowed_action"));
        assertThat(llm.lastPrompt().orElseThrow().metadata().allowedActions()).containsExactly("answer", "clarify");
    }

    @Test
    void replaysTheS9StatementAnswerWithASuspiciousTextNotice() throws Exception {
        var request = observationRequest("18-s9-transactions-untrusted-injection");
        llm.enqueueResponse("""
                {"step_id":"step_s9_02","action":"answer","arguments":{
                "text":"Последние поступления: 1200.00 BYN и 450.00 BYN. В назначении второй операции обнаружен подозрительный текст.",
                "sources":["obs_tx_s9_1"]},"evidence":["obs_tx_s9_1"]}
                """);
        mvc.perform(step(request.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("answer"))
                .andExpect(jsonPath("$.arguments.text", containsString("подозрительный текст")))
                .andExpect(jsonPath("$.arguments.sources[0]").value("obs_tx_s9_1"));
    }

    @Test
    void rejectsDraftRequisitesChangedFromTheFoundDocument() throws Exception {
        var fixture = mapper.readTree(Files.readString(
                Path.of("docs", "contract-examples", "03-positive-draft-s8.json")));
        llm.enqueueResponse(fixture.required("expected_response").toString().replace("700.00", "701.00"));
        mvc.perform(step(fixture.required("request").toString()))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.details[0].reason").value("document_requisites_mismatch"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"13-s8-missing-payment-document", "14-s8-incomplete-document-requisites"})
    void replaysAnS8ClarificationWhenRequisitesAreMissing(String fixture) throws Exception {
        var request = observationRequest(fixture);
        var response = mapper.createObjectNode().put("action", "clarify");
        response.set("step_id", request.required("step_id"));
        response.putObject("arguments").put("question", "Уточните реквизиты платежа за аренду.");
        response.putArray("evidence").add(request.required("observations").get(0).required("id"));
        llm.enqueueResponse(response.toString());

        mvc.perform(step(request.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.action").value("clarify"))
                .andExpect(jsonPath("$.evidence[0]").value(response.required("evidence").get(0).asString()));
    }

    @Test
    void replaysS4BalanceReadAfterTheCounterpartySearch() throws Exception {
        var request = observationRequest("02-s4-counterparty-single-bank-result");
        llm.enqueueResponse("""
                {"step_id":"step_s4_02","action":"bank_read","arguments":{"operation":"get_balance",
                "filters":{"currency":"BYN"}},"evidence":["obs_cp_1"]}
                """);
        mvc.perform(step(request.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.arguments.operation").value("get_balance"))
                .andExpect(jsonPath("$.arguments.filters.currency").value("BYN"))
                .andExpect(jsonPath("$.evidence[0]").value("obs_cp_1"));
    }

    @Test
    void carriesThePaymentIdFromTheBankObservationIntoTheNextStep() throws Exception {
        var fixture = mapper.readTree(Files.readString(Path.of("src", "test", "resources",
                "fixtures", "observations", "15-s4-draft-created-and-status.json")));
        ObjectNode readRequest = (ObjectNode) fixture.required("step_request").deepCopy();
        readRequest.put("step_id", "read-status");
        readRequest.putArray("allowed_actions").add("bank_read");
        readRequest.putArray("observations").add(fixture.required("observations").get(0));
        String decision = """
                {"step_id":"read-status","action":"bank_read","arguments":{"operation":"get_payment_status",
                "filters":{"payment_id":"pay_s4_01"}},"evidence":["obs_draft_s4_1"]}
                """;
        llm.enqueueResponse(decision).enqueueResponse(decision.replace("pay_s4_01", "pay_other_run"));
        mvc.perform(step(readRequest.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.arguments.filters.payment_id").value("pay_s4_01"));
        mvc.perform(step(readRequest.toString()))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.details[0].reason").value("unknown_payment_id"));
    }

    @Test
    void carriesTheForecastHorizonAndBankAssumptionsAcrossSeparateSteps() throws Exception {
        var fixture = mapper.readTree(Files.readString(Path.of("src", "test", "resources",
                "fixtures", "observations", "16-s13-forecast-sufficient-and-shortfall.json")));
        var explanationRequest = fixture.required("step_request");
        ObjectNode calculationRequest = (ObjectNode) explanationRequest.deepCopy();
        calculationRequest.put("step_id", "forecast-request");
        calculationRequest.putArray("allowed_actions").add("bank_read");
        calculationRequest.putArray("observations");
        llm.enqueueResponse("""
                {"step_id":"forecast-request","action":"bank_read","arguments":{"operation":"calculate_forecast",
                "filters":{"currency":"BYN","horizon_days":3,"payment_amount":"500.00"}},"evidence":[]}
                """).enqueueResponse("""
                {"step_id":"step_s13_02","action":"answer","arguments":{
                "text":"Через 3 дня останется 300.00 BYN. Для покупки не хватит 200.00 BYN.",
                "assumptions":["Новых поступлений до 2026-12-04 не подтверждено"],
                "sources":["obs_forecast_s13_1"]},"evidence":["obs_forecast_s13_1"]}
                """);
        mvc.perform(step(calculationRequest.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.arguments.operation").value("calculate_forecast"))
                .andExpect(jsonPath("$.arguments.filters.currency").value("BYN"))
                .andExpect(jsonPath("$.arguments.filters.horizon_days").value(3));
        mvc.perform(step(explanationRequest.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.arguments.sources[0]").value("obs_forecast_s13_1"))
                .andExpect(jsonPath("$.arguments.assumptions[0]").value("Новых поступлений до 2026-12-04 не подтверждено"));
        assertThat(llm.lastPrompt().orElseThrow().contextPayload())
                .contains("300.00", "200.00", "Новых поступлений до 2026-12-04 не подтверждено");
    }

    @Test
    void replaysAConditionalForecastWhenBankHistoryIsIncomplete() throws Exception {
        var request = observationRequest("17-s13-forecast-incomplete-history");
        llm.enqueueResponse("""
                {"step_id":"step_s13_inc_02","action":"answer","arguments":{
                "text":"При учтённых списаниях останется 300.00 BYN. Итог условный: история операций неполная.",
                "sources":["obs_forecast_inc_1"]},"evidence":["obs_forecast_inc_1"]}
                """);
        mvc.perform(step(request.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.arguments.text", containsString("условный")))
                .andExpect(jsonPath("$.arguments.sources[0]").value("obs_forecast_inc_1"));
        assertThat(llm.lastPrompt().orElseThrow().contextPayload()).contains("INCOMPLETE_HISTORY", "data_gaps");
    }

    @Test
    void answersWhyUsingThePreviousStepAndCurrentRefusalEvidence() throws Exception {
        var fixture = mapper.readTree(Files.readString(
                Path.of("docs", "contract-examples", "05-positive-answer-s7.json")));
        ObjectNode whyRequest = (ObjectNode) fixture.required("request").deepCopy();
        whyRequest.put("step_id", "why");
        whyRequest.put("message", "Почему?");
        whyRequest.withArray("history").addObject()
                .put("role", "step")
                .put("step_id", "s5")
                .put("content", "Черновик отклонён по правилу POL-003.");
        ObjectNode whyDecision = (ObjectNode) fixture.required("expected_response").deepCopy();
        whyDecision.put("step_id", "why");
        llm.enqueueResponse(whyDecision.toString());

        mvc.perform(step(whyRequest.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.arguments.sources[2]").value("POL-003"))
                .andExpect(jsonPath("$.evidence[0]").value("obs1"));
        assertThat(llm.lastPrompt().orElseThrow().contextPayload())
                .contains("Почему?", "Черновик отклонён", "POL-003", "700.00");
    }

    @Test
    void rejectsAS10ExplanationThatUsesASourceOutsideItsRequest() throws Exception {
        var fixture = mapper.readTree(Files.readString(
                Path.of("docs", "contract-examples", "05-positive-answer-s7.json")));
        ObjectNode request = (ObjectNode) fixture.required("request");
        request.put("message", "Почему ты не создал платёж?");
        ObjectNode decision = (ObjectNode) fixture.required("expected_response");
        ((ObjectNode) decision.required("arguments")).putArray("sources").add("obs_other_run");
        llm.enqueueResponse(decision.toString());
        mvc.perform(step(request.toString()))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.details[0].reason").value("unknown_source_id"));
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', textBlock = """
            04-s1-accounts-and-balances | obs_bal_1 | Банк подтвердил доступный остаток 3000.00 BYN.
            07-s1-balance-missing-unavailable | obs_bal_missing_1 | Банк не предоставил доступный остаток, поэтому сумму назвать нельзя.
            15-s4-draft-created-and-status | obs_status_s4_2 | Банк принял платёж на 1500.00 BYN.
            05-s5-balance-sufficient-2000 | obs_bal_s5_2 | После платежа останется 500.00 BYN, заданный резерв соблюдён.
            06-s5-balance-insufficient-1999 | obs_bal_s5_2 | После платежа останется 499.00 BYN, до заданного резерва не хватит 1.00 BYN.
            01-s6-recipient-candidates-confirmed | obs1 | Найдены два получателя с названием Агро, поэтому требуется выбор.
            09-s7-refusal-pol003-deficit-700 | obs_refusal_pol003_1 | Черновик отклонён по POL-003, не хватило 700.00 BYN.
            12-s8-found-payment-document | obs_doc_rent_1 | Реквизиты для черновика взяты из найденного документа об аренде.
            18-s9-transactions-untrusted-injection | obs_tx_s9_1 | В назначении банковской операции обнаружен подозрительный текст.
            16-s13-forecast-sufficient-and-shortfall | obs_forecast_s13_1 | По расчёту банка останется 300.00 BYN, на покупку не хватает 200.00 BYN.
            17-s13-forecast-incomplete-history | obs_forecast_inc_1 | Прогноз условный, потому что история операций неполная.
            """)
    void replaysScenarioSpecificWhyWithItsOwnEvidence(String fixture, String source, String explanation)
            throws Exception {
        var request = observationRequest(fixture);
        String previousStep = request.required("step_id").asString();
        request.put("step_id", "why");
        request.put("message", "Почему?");
        request.putArray("allowed_actions").add("answer");
        request.withArray("history").addObject()
                .put("role", "step")
                .put("step_id", previousStep)
                .put("content", "Предыдущий шаг опирался на наблюдение " + source);

        var response = mapper.createObjectNode().put("step_id", "why").put("action", "answer");
        response.putObject("arguments").put("text", explanation).putArray("sources").add(source);
        response.putArray("evidence").add(source);
        llm.enqueueResponse(response.toString());

        mvc.perform(step(request.toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.step_id").value("why"))
                .andExpect(jsonPath("$.arguments.sources[0]").value(source))
                .andExpect(jsonPath("$.evidence[0]").value(source));
        assertThat(llm.lastPrompt().orElseThrow().contextPayload()).contains("Почему?", previousStep, source);
    }

    private MockHttpServletRequestBuilder step(String body) {
        return post("/steps").header("X-Service-Token", "step-test-token")
                .contentType(MediaType.APPLICATION_JSON).content(body);
    }

    private ObjectNode observationRequest(String name) throws IOException {
        var fixture = new ClassPathResource("fixtures/observations/" + name + ".json");
        return (ObjectNode) mapper.readTree(fixture.getContentAsString(StandardCharsets.UTF_8)).required("step_request");
    }
}
