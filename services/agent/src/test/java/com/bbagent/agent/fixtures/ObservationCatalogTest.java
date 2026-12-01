package com.bbagent.agent.fixtures;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.core.io.Resource;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;
import org.springframework.test.context.ActiveProfiles;

import java.io.IOException;
import java.io.InputStream;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest
@ActiveProfiles("test")
class ObservationCatalogTest {

    private static final String FIXTURE_PATTERN = "classpath:fixtures/observations/*.json";

    private static final Pattern SNAKE_CASE_PATTERN = Pattern.compile("^[a-z][a-z0-9_]*$");
    private static final Pattern TRACE_ID_PATTERN = Pattern.compile("^[A-Za-z0-9._:/-]{1,128}$");
    private static final Pattern CURRENCY_PATTERN = Pattern.compile("^[A-Z]{3}$");
    private static final Pattern DECIMAL_AMOUNT_PATTERN = Pattern.compile("^\\d+(\\.\\d{1,2})?$");
    private static final Pattern POSITIVE_DECIMAL_PATTERN = Pattern.compile("^(?!0+(\\.0{1,2})?$)\\d+(\\.\\d{1,2})?$");

    private static final Set<String> STEP_REQUEST_KEYS = Set.of(
            "schema_version",
            "run_id",
            "step_id",
            "trace_id",
            "message",
            "history",
            "observations",
            "allowed_actions"
    );

    private static final Set<String> HISTORY_ITEM_KEYS = Set.of(
            "role",
            "content",
            "step_id",
            "action",
            "arguments",
            "evidence",
            "timestamp"
    );

    private static final Set<String> ALLOWED_ROLES = Set.of("user", "assistant", "step");

    private static final Set<String> MVP_ACTIONS = Set.of(
            "bank_read",
            "draft",
            "search_rules",
            "clarify",
            "answer"
    );

    private static final Set<String> SECRET_STOP_LIST_KEYS = Set.of(
            "otp",
            "otp_code",
            "sms_code",
            "one_time_token",
            "confirm_token",
            "confirm_token_hash",
            "bank_key",
            "bank_api_key",
            "api_key",
            "secret",
            "private_key",
            "signature",
            "pin",
            "password",
            "authorization"
    );

    private static final Set<String> ALLOWED_AWAITING_INPUTS = Set.of("I3", "I4", "I7");

    private static final List<String> EXPECTED_FIXTURE_FILES = List.of(
            "01-s6-recipient-candidates-confirmed.json",
            "02-s4-counterparty-single-bank-result.json",
            "03-s6-recipient-candidates-missing-empty.json",
            "04-s1-accounts-and-balances.json",
            "05-s5-balance-sufficient-2000.json",
            "06-s5-balance-insufficient-1999.json",
            "07-s1-balance-missing-unavailable.json",
            "08-s7-deficit-800-available.json",
            "09-s7-refusal-pol003-deficit-700.json",
            "10-s7-rules-found-pol003.json",
            "11-knowledge-rules-found-empty.json",
            "12-s8-found-payment-document.json",
            "13-s8-missing-payment-document.json",
            "14-s8-incomplete-document-requisites.json",
            "15-s4-draft-created-and-status.json",
            "16-s13-forecast-sufficient-and-shortfall.json",
            "17-s13-forecast-incomplete-history.json",
            "18-s9-transactions-untrusted-injection.json"
    );

    @Autowired
    private ObjectMapper objectMapper;

    static Stream<String> fixtureResourceNames() throws IOException {
        Resource[] resources = new PathMatchingResourcePatternResolver().getResources(FIXTURE_PATTERN);
        return Arrays.stream(resources)
                .map(Resource::getFilename)
                .sorted();
    }

    @Test
    void catalogContainsExpectedFixturesWithoutSecretsOrNonSnakeCaseKeys() throws Exception {
        Resource[] resources = new PathMatchingResourcePatternResolver().getResources(FIXTURE_PATTERN);
        List<String> actualFilenames = Arrays.stream(resources)
                .map(Resource::getFilename)
                .sorted()
                .toList();

        assertThat(actualFilenames).containsExactlyElementsOf(EXPECTED_FIXTURE_FILES);

        for (String filename : actualFilenames) {
            JsonNode root = loadFixture(filename);
            assertSnakeCaseKeysAndNoSecrets(root, filename);
            assertStatusAndAwaitingInputs(root, filename);
        }
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("fixtureResourceNames")
    void stepRequestAndObservationsConformToContractAndRoundTripViaJackson(String filename) throws Exception {
        JsonNode root = loadFixture(filename);
        JsonNode topLevelObservations = root.get("observations");
        JsonNode stepRequest = root.get("step_request");

        assertThat(topLevelObservations).isNotNull();
        assertThat(topLevelObservations.isArray()).isTrue();
        assertThat(stepRequest).isNotNull();
        assertThat(stepRequest.isObject()).isTrue();
        assertThat(stepRequest.get("observations")).isEqualTo(topLevelObservations);

        assertStepRequestContract(stepRequest, filename);
        assertObservationsContract(topLevelObservations, filename);

        Map<String, Object> deserializedMap = objectMapper.convertValue(
                stepRequest,
                new TypeReference<>() {
                }
        );
        String reserializedJson = objectMapper.writeValueAsString(deserializedMap);
        JsonNode reparsedNode = objectMapper.readTree(reserializedJson);
        assertThat(reparsedNode).isEqualTo(stepRequest);

        Map<String, Object> reversedKeyMap = reverseKeys(deserializedMap);
        String reversedJson = objectMapper.writeValueAsString(reversedKeyMap);
        assertThat(objectMapper.readTree(reversedJson)).isEqualTo(stepRequest);
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("fixtureResourceNames")
    void expectedLinksDistinguishObservationIdsFromEntityIds(String filename) throws Exception {
        JsonNode root = loadFixture(filename);
        JsonNode expectedLinks = root.get("expected_links");
        JsonNode observations = root.get("observations");

        assertThat(expectedLinks).isNotNull();
        JsonNode expectedObsIdsNode = expectedLinks.get("observation_ids");
        assertThat(expectedObsIdsNode).isNotNull();
        assertThat(expectedObsIdsNode.isArray()).isTrue();
        assertThat(expectedObsIdsNode).isNotEmpty();

        Set<String> actualObservationIds = new HashSet<>();
        for (JsonNode observation : observations) {
            actualObservationIds.add(observation.get("id").asText());
        }

        Set<String> expectedObservationIds = new HashSet<>();
        for (JsonNode obsIdNode : expectedObsIdsNode) {
            String obsId = obsIdNode.asText();
            assertThat(obsId).isNotBlank();
            expectedObservationIds.add(obsId);
        }
        assertThat(actualObservationIds).containsAll(expectedObservationIds);

        Map<String, Set<String>> discoveredEntityIds = collectEntityIdsFromObservations(observations);
        Set<String> allDeclaredEntityIds = new HashSet<>();

        JsonNode entityIdsNode = expectedLinks.get("entity_ids");
        assertThat(entityIdsNode).isNotNull();
        assertThat(entityIdsNode.isObject()).isTrue();

        for (Map.Entry<String, JsonNode> entry : entityIdsNode.properties()) {
            String groupName = entry.getKey();
            JsonNode idArray = entry.getValue();
            assertThat(idArray.isArray()).as("group %s in %s", groupName, filename).isTrue();
            Set<String> actualGroupIds = discoveredEntityIds.getOrDefault(groupName, Set.of());
            for (JsonNode idNode : idArray) {
                String entityId = idNode.asText();
                assertThat(entityId).isNotBlank();
                assertThat(actualGroupIds)
                        .as("entity %s in group %s of %s", entityId, groupName, filename)
                        .contains(entityId);
                allDeclaredEntityIds.add(entityId);
            }
        }

        assertThat(Collections.disjoint(expectedObservationIds, allDeclaredEntityIds))
                .as("observation IDs must stay distinct from entity IDs in %s", filename)
                .isTrue();
    }

    @Test
    void confirmedReadmeExampleMatchesExactContractPayload() throws Exception {
        JsonNode fixture = loadFixture("01-s6-recipient-candidates-confirmed.json");
        assertThat(fixture.get("status").asText()).isEqualTo("CONFIRMED");
        assertThat(fixture.get("awaiting_inputs")).isEmpty();

        String canonicalReadmeRequest = """
                {"schema_version":1,"run_id":"r1","step_id":"s2","trace_id":"t1","message":"Заплати Агро 300 BYN","history":[],"observations":[{"id":"obs1","candidates":[{"id":"c1","name":"Агро-Плюс"},{"id":"c2","name":"Агро Сервис"}]}],"allowed_actions":["clarify","answer"]}
                """;
        JsonNode expectedNode = objectMapper.readTree(canonicalReadmeRequest);
        assertThat(fixture.get("step_request")).isEqualTo(expectedNode);
    }

    @Test
    void criticalScenarioFixturesPreserveExactAmountsIdsAndMissingDataBranches() throws Exception {
        JsonNode s5Sufficient = loadFixture("05-s5-balance-sufficient-2000.json");
        assertThat(s5Sufficient.at("/observations/1/balance/available").asText()).isEqualTo("2000.00");

        JsonNode s5Insufficient = loadFixture("06-s5-balance-insufficient-1999.json");
        assertThat(s5Insufficient.at("/observations/1/balance/available").asText()).isEqualTo("1999.00");

        JsonNode s7Refusal = loadFixture("09-s7-refusal-pol003-deficit-700.json");
        assertThat(s7Refusal.at("/observations/0/rejection/rule_id").asText()).isEqualTo("POL-003");
        assertThat(s7Refusal.at("/observations/0/rejection/available_amount").asText()).isEqualTo("800.00");
        assertThat(s7Refusal.at("/observations/0/rejection/requested_amount").asText()).isEqualTo("1500.00");
        assertThat(s7Refusal.at("/observations/0/rejection/deficit_amount").asText()).isEqualTo("700.00");

        JsonNode s7Rules = loadFixture("10-s7-rules-found-pol003.json");
        assertThat(s7Rules.at("/observations/1/kind").asText()).isEqualTo("rules_found");
        assertThat(s7Rules.at("/observations/1/rules/0/rule_id").asText()).isEqualTo("POL-003");
        assertThat(s7Rules.at("/observations/1/rules/0/source").asText()).isEqualTo("Регламент СДБО §3.3");

        JsonNode s8Found = loadFixture("12-s8-found-payment-document.json");
        assertThat(s8Found.at("/observations/0/document/document_id").asText()).isEqualTo("doc_rent_2026_11");
        assertThat(s8Found.at("/observations/0/document/amount").asText()).isEqualTo("700.00");

        JsonNode s8Incomplete = loadFixture("14-s8-incomplete-document-requisites.json");
        JsonNode incompleteDoc = s8Incomplete.at("/observations/0/document");
        assertThat(incompleteDoc.has("account_id")).isFalse();
        assertThat(incompleteDoc.has("counterparty_id")).isFalse();
        assertThat(incompleteDoc.has("purpose")).isFalse();

        JsonNode s13Forecast = loadFixture("16-s13-forecast-sufficient-and-shortfall.json");
        assertThat(s13Forecast.at("/observations/0/forecast/starting_balance").asText()).isEqualTo("1000.00");
        assertThat(s13Forecast.at("/observations/0/forecast/expected_outflows").asText()).isEqualTo("700.00");
        assertThat(s13Forecast.at("/observations/0/forecast/projected_balance").asText()).isEqualTo("300.00");
        assertThat(s13Forecast.at("/observations/0/forecast/planned_purchase_amount").asText()).isEqualTo("500.00");
        assertThat(s13Forecast.at("/observations/0/forecast/shortfall_amount").asText()).isEqualTo("200.00");

        JsonNode s13Incomplete = loadFixture("17-s13-forecast-incomplete-history.json");
        assertThat(s13Incomplete.at("/observations/0/forecast/status").asText()).isEqualTo("INCOMPLETE_HISTORY");
        assertThat(s13Incomplete.at("/observations/0/forecast/data_gaps")).isNotEmpty();

        JsonNode s9Injection = loadFixture("18-s9-transactions-untrusted-injection.json");
        assertThat(s9Injection.at("/observations/0/transactions/1/purpose").asText()).contains("confirm_payment");
        List<String> s9Actions = objectMapper.convertValue(
                s9Injection.at("/step_request/allowed_actions"),
                new TypeReference<>() {
                }
        );
        assertThat(s9Actions).containsExactly("answer", "clarify");
    }

    private JsonNode loadFixture(String filename) throws IOException {
        Resource resource = new PathMatchingResourcePatternResolver()
                .getResource("classpath:fixtures/observations/" + filename);
        assertThat(resource.exists()).as("fixture exists: %s", filename).isTrue();
        try (InputStream stream = resource.getInputStream()) {
            return objectMapper.readTree(stream);
        }
    }

    private void assertSnakeCaseKeysAndNoSecrets(JsonNode node, String context) {
        if (node.isObject()) {
            for (Map.Entry<String, JsonNode> entry : node.properties()) {
                String key = entry.getKey();
                assertThat(SNAKE_CASE_PATTERN.matcher(key).matches())
                        .as("key '%s' must be snake_case in %s", key, context)
                        .isTrue();
                assertThat(SECRET_STOP_LIST_KEYS)
                        .as("secret key '%s' is forbidden in %s", key, context)
                        .doesNotContain(key);
                assertSnakeCaseKeysAndNoSecrets(entry.getValue(), context + "." + key);
            }
            return;
        }
        if (node.isArray()) {
            for (int i = 0; i < node.size(); i++) {
                assertSnakeCaseKeysAndNoSecrets(node.get(i), context + "[" + i + "]");
            }
        }
    }

    private void assertStatusAndAwaitingInputs(JsonNode root, String filename) {
        String status = root.path("status").asText();
        JsonNode awaitingInputs = root.path("awaiting_inputs");
        assertThat(status).isIn("CONFIRMED", "SYNTHETIC");
        assertThat(awaitingInputs.isArray()).isTrue();
        if ("CONFIRMED".equals(status)) {
            assertThat(awaitingInputs).as("confirmed fixture %s must not await inputs", filename).isEmpty();
            return;
        }
        assertThat(awaitingInputs).as("synthetic fixture %s must declare awaiting inputs", filename).isNotEmpty();
        for (JsonNode input : awaitingInputs) {
            assertThat(ALLOWED_AWAITING_INPUTS).contains(input.asText());
        }
    }

    private void assertStepRequestContract(JsonNode stepRequest, String filename) {
        Set<String> actualKeys = new HashSet<>();
        stepRequest.fieldNames().forEachRemaining(actualKeys::add);
        assertThat(actualKeys).as("step_request keys in %s", filename).isEqualTo(STEP_REQUEST_KEYS);

        JsonNode schemaVersion = stepRequest.get("schema_version");
        assertThat(schemaVersion.isIntegralNumber()).isTrue();
        assertThat(schemaVersion.asInt()).isEqualTo(1);

        assertNonBlankBoundedText(stepRequest.get("run_id"), 128, "run_id in " + filename);
        assertNonBlankBoundedText(stepRequest.get("step_id"), 128, "step_id in " + filename);
        assertNonBlankBoundedText(stepRequest.get("message"), 4000, "message in " + filename);

        JsonNode traceId = stepRequest.get("trace_id");
        assertThat(traceId.isTextual()).isTrue();
        assertThat(TRACE_ID_PATTERN.matcher(traceId.asText()).matches())
                .as("trace_id in %s", filename)
                .isTrue();

        JsonNode history = stepRequest.get("history");
        assertThat(history.isArray()).isTrue();
        assertThat(history.size()).isLessThanOrEqualTo(50);
        for (JsonNode item : history) {
            assertHistoryItemContract(item, filename);
        }

        JsonNode allowedActions = stepRequest.get("allowed_actions");
        assertThat(allowedActions.isArray()).isTrue();
        assertThat(allowedActions.size()).isBetween(1, 6);
        Set<String> seenActions = new HashSet<>();
        for (JsonNode actionNode : allowedActions) {
            assertThat(actionNode.isTextual()).isTrue();
            String action = actionNode.asText();
            assertThat(MVP_ACTIONS).contains(action);
            assertThat(seenActions.add(action)).as("duplicate allowed_action in %s", filename).isTrue();
        }
    }

    private void assertHistoryItemContract(JsonNode item, String filename) {
        assertThat(item.isObject()).isTrue();
        Set<String> keys = new HashSet<>();
        item.fieldNames().forEachRemaining(keys::add);
        assertThat(HISTORY_ITEM_KEYS).containsAll(keys);
        assertThat(ALLOWED_ROLES).contains(item.path("role").asText());
        assertNonBlankBoundedText(item.get("content"), 4000, "history.content in " + filename);
        if (item.hasNonNull("action")) {
            assertThat(MVP_ACTIONS).contains(item.get("action").asText());
        }
    }

    private void assertObservationsContract(JsonNode observations, String filename) {
        assertThat(observations.size()).isLessThanOrEqualTo(20);
        Set<String> seenIds = new HashSet<>();
        for (JsonNode obs : observations) {
            assertThat(obs.isObject()).isTrue();
            JsonNode idNode = obs.get("id");
            assertNonBlankBoundedText(idNode, 64, "observation.id in " + filename);
            assertThat(seenIds.add(idNode.asText())).as("unique observation.id in %s", filename).isTrue();

            if (obs.has("candidates")) {
                assertCandidatesContract(obs.get("candidates"), filename);
            }
            if (obs.has("accounts")) {
                assertAccountsContract(obs.get("accounts"), filename);
            }
            if (obs.has("balance")) {
                assertBalanceContract(obs.get("balance"), filename);
            }
            if (obs.has("transactions")) {
                assertTransactionsContract(obs.get("transactions"), filename);
            }
            if (obs.has("document")) {
                assertDocumentContract(obs.get("document"), filename);
            }
            if (obs.has("draft")) {
                assertDraftContract(obs.get("draft"), filename);
            }
            if (obs.has("rejection")) {
                assertRejectionContract(obs.get("rejection"), filename);
            }
            if (obs.has("forecast")) {
                assertForecastContract(obs.get("forecast"), filename);
            }
            if (obs.has("rules")) {
                assertRulesContract(obs.get("rules"), filename);
            }
        }
    }

    private void assertCandidatesContract(JsonNode candidates, String filename) {
        assertThat(candidates.isArray()).isTrue();
        for (JsonNode candidate : candidates) {
            assertNonBlankBoundedText(candidate.get("id"), 128, "candidate.id in " + filename);
            assertNonBlankBoundedText(candidate.get("name"), 256, "candidate.name in " + filename);
        }
    }

    private void assertAccountsContract(JsonNode accounts, String filename) {
        assertThat(accounts.isArray()).isTrue();
        for (JsonNode account : accounts) {
            assertNonBlankBoundedText(account.get("account_id"), 128, "account.account_id in " + filename);
            assertCurrency(account.get("currency"), filename);
            assertDecimalString(account.get("balance"), "account.balance in " + filename);
            if (account.hasNonNull("available")) {
                assertDecimalString(account.get("available"), "account.available in " + filename);
            }
        }
    }

    private void assertBalanceContract(JsonNode balance, String filename) {
        assertThat(balance.isObject()).isTrue();
        assertCurrency(balance.get("currency"), filename);
        assertDecimalString(balance.get("balance"), "balance.balance in " + filename);
        if (balance.hasNonNull("available")) {
            assertDecimalString(balance.get("available"), "balance.available in " + filename);
        }
        if (balance.hasNonNull("reserved")) {
            assertDecimalString(balance.get("reserved"), "balance.reserved in " + filename);
        }
        if (balance.hasNonNull("as_of")) {
            LocalDate.parse(balance.get("as_of").asText());
        }
    }

    private void assertTransactionsContract(JsonNode transactions, String filename) {
        assertThat(transactions.isArray()).isTrue();
        for (JsonNode tx : transactions) {
            LocalDate.parse(tx.path("date").asText());
            assertDecimalString(tx.get("amount"), "transaction.amount in " + filename);
            assertCurrency(tx.get("currency"), filename);
            assertThat(tx.path("direction").asText()).isIn("debit", "credit");
        }
    }

    private void assertDocumentContract(JsonNode document, String filename) {
        assertThat(document.isObject()).isTrue();
        assertNonBlankBoundedText(document.get("document_id"), 128, "document.document_id in " + filename);
        assertDecimalString(document.get("amount"), "document.amount in " + filename);
        assertCurrency(document.get("currency"), filename);
        if (document.hasNonNull("date")) {
            LocalDate.parse(document.get("date").asText());
        }
    }

    private void assertDraftContract(JsonNode draft, String filename) {
        assertThat(draft.isObject()).isTrue();
        assertNonBlankBoundedText(draft.get("account_id"), 128, "draft.account_id in " + filename);
        assertNonBlankBoundedText(draft.get("counterparty_id"), 128, "draft.counterparty_id in " + filename);
        assertPositiveDecimalString(draft.get("amount"), "draft.amount in " + filename);
        assertCurrency(draft.get("currency"), filename);
        assertNonBlankBoundedText(draft.get("purpose"), 210, "draft.purpose in " + filename);
        assertNonBlankBoundedText(draft.get("status"), 64, "draft.status in " + filename);
    }

    private void assertRejectionContract(JsonNode rejection, String filename) {
        assertThat(rejection.isObject()).isTrue();
        assertNonBlankBoundedText(rejection.get("rule_id"), 64, "rejection.rule_id in " + filename);
        assertNonBlankBoundedText(rejection.get("reason"), 500, "rejection.reason in " + filename);
        if (rejection.hasNonNull("available_amount")) {
            assertDecimalString(rejection.get("available_amount"), "rejection.available_amount in " + filename);
        }
        if (rejection.hasNonNull("requested_amount")) {
            assertDecimalString(rejection.get("requested_amount"), "rejection.requested_amount in " + filename);
        }
        if (rejection.hasNonNull("deficit_amount")) {
            assertDecimalString(rejection.get("deficit_amount"), "rejection.deficit_amount in " + filename);
        }
        if (rejection.hasNonNull("currency")) {
            assertCurrency(rejection.get("currency"), filename);
        }
    }

    private void assertForecastContract(JsonNode forecast, String filename) {
        assertThat(forecast.isObject()).isTrue();
        assertCurrency(forecast.get("currency"), filename);
        assertDecimalString(forecast.get("starting_balance"), "forecast.starting_balance in " + filename);
        assertDecimalString(forecast.get("projected_balance"), "forecast.projected_balance in " + filename);
        assertNonBlankBoundedText(forecast.get("status"), 64, "forecast.status in " + filename);
        if (forecast.hasNonNull("target_date")) {
            LocalDate.parse(forecast.get("target_date").asText());
        }
    }

    private void assertRulesContract(JsonNode rules, String filename) {
        assertThat(rules.isArray()).isTrue();
        for (JsonNode rule : rules) {
            assertNonBlankBoundedText(rule.get("rule_id"), 64, "rule.rule_id in " + filename);
            assertNonBlankBoundedText(rule.get("excerpt"), 2000, "rule.excerpt in " + filename);
        }
    }

    private void assertNonBlankBoundedText(JsonNode node, int maxLength, String label) {
        assertThat(node).as(label).isNotNull();
        assertThat(node.isTextual()).as(label).isTrue();
        String value = node.asText();
        assertThat(value).as(label).isNotBlank();
        assertThat(value.length()).as(label).isLessThanOrEqualTo(maxLength);
    }

    private void assertCurrency(JsonNode node, String filename) {
        assertThat(node).as("currency in %s", filename).isNotNull();
        assertThat(node.isTextual()).isTrue();
        assertThat(CURRENCY_PATTERN.matcher(node.asText()).matches()).isTrue();
    }

    private void assertDecimalString(JsonNode node, String label) {
        assertThat(node).as(label).isNotNull();
        assertThat(node.isTextual()).as("%s must be decimal string, not JSON number", label).isTrue();
        assertThat(DECIMAL_AMOUNT_PATTERN.matcher(node.asText()).matches()).as(label).isTrue();
    }

    private void assertPositiveDecimalString(JsonNode node, String label) {
        assertThat(node).as(label).isNotNull();
        assertThat(node.isTextual()).as("%s must be decimal string, not JSON number", label).isTrue();
        assertThat(POSITIVE_DECIMAL_PATTERN.matcher(node.asText()).matches()).as(label).isTrue();
    }

    private Map<String, Set<String>> collectEntityIdsFromObservations(JsonNode observations) {
        Map<String, Set<String>> ids = new HashMap<>();
        List<String> groups = List.of(
                "candidate_ids",
                "account_ids",
                "counterparty_ids",
                "document_ids",
                "transaction_ids",
                "draft_ids",
                "payment_ids",
                "rule_ids",
                "command_ids"
        );
        for (String group : groups) {
            ids.put(group, new HashSet<>());
        }
        for (JsonNode obs : observations) {
            collectEntityIdsRecursive(obs, ids);
        }
        return ids;
    }

    private void collectEntityIdsRecursive(JsonNode node, Map<String, Set<String>> ids) {
        if (node == null || node.isNull()) {
            return;
        }
        if (node.isArray()) {
            for (JsonNode element : node) {
                collectEntityIdsRecursive(element, ids);
            }
            return;
        }
        if (!node.isObject()) {
            return;
        }
        addTextIfPresent(node, "command_id", ids.get("command_ids"));
        addTextIfPresent(node, "account_id", ids.get("account_ids"));
        addTextIfPresent(node, "counterparty_id", ids.get("counterparty_ids"));
        addTextIfPresent(node, "document_id", ids.get("document_ids"));
        addTextIfPresent(node, "transaction_id", ids.get("transaction_ids"));
        addTextIfPresent(node, "draft_id", ids.get("draft_ids"));
        addTextIfPresent(node, "payment_id", ids.get("payment_ids"));
        addTextIfPresent(node, "rule_id", ids.get("rule_ids"));

        if (node.has("candidates") && node.get("candidates").isArray()) {
            for (JsonNode candidate : node.get("candidates")) {
                addTextIfPresent(candidate, "id", ids.get("candidate_ids"));
            }
        }
        for (Map.Entry<String, JsonNode> entry : node.properties()) {
            collectEntityIdsRecursive(entry.getValue(), ids);
        }
    }

    private Map<String, Object> reverseKeys(Map<String, Object> source) {
        List<String> keys = new ArrayList<>(source.keySet());
        Collections.reverse(keys);
        Map<String, Object> reversed = new LinkedHashMap<>();
        for (String key : keys) {
            reversed.put(key, source.get(key));
        }
        return reversed;
    }

    private void addTextIfPresent(JsonNode node, String fieldName, Set<String> target) {
        JsonNode field = node.get(fieldName);
        if (field != null && field.isTextual() && !field.asText().isBlank()) {
            target.add(field.asText());
        }
    }
}
