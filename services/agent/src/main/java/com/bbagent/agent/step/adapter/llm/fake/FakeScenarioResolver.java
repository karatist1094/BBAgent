package com.bbagent.agent.step.adapter.llm.fake;

import com.bbagent.agent.step.application.port.LlmPrompt;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Deterministic Checkpoint 1 scenario resolver for {@link FakeLlmClient} when handling
 * structured prompts built by {@code PromptContextBuilder}.
 */
final class FakeScenarioResolver {

    private static final ObjectMapper MAPPER = JsonMapper.builder().build();

    private static final Pattern STEP_CONTEXT_PATTERN = Pattern.compile(
            "<step_context>\\s*(.*?)\\s*</step_context>", Pattern.DOTALL);
    private static final Pattern USER_MESSAGE_PATTERN = Pattern.compile(
            "<user_message[^>]*>\\s*(.*?)\\s*</user_message>", Pattern.DOTALL);
    private static final Pattern HISTORY_PATTERN = Pattern.compile(
            "<untrusted_history>\\s*(.*?)\\s*</untrusted_history>", Pattern.DOTALL);
    private static final Pattern OBSERVATIONS_PATTERN = Pattern.compile(
            "<untrusted_observations>\\s*(.*?)\\s*</untrusted_observations>", Pattern.DOTALL);

    private static final Pattern RESERVE_PATTERN = Pattern.compile(
            "(?i)(?:минимум|резерв)\\s+(\\d+(?:[\\s\\u00a0]\\d{3})*(?:[.,]\\d{1,2})?)");
    private static final Pattern AMOUNT_PATTERN = Pattern.compile(
            "(\\d+(?:[\\s\\u00a0]\\d{3})*(?:[.,]\\d{1,2})?)");
    private static final Pattern CURRENCY_PATTERN = Pattern.compile(
            "(?i)\\b(BYN|USD|EUR|RUB)\\b");
    private static final Pattern ISO_DATE_PATTERN = Pattern.compile(
            "\\b(\\d{4}-\\d{2}-\\d{2})\\b");
    private static final Pattern HORIZON_DAYS_PATTERN = Pattern.compile(
            "(?i)(?:через|на|за)\\s+(\\d{1,3})\\s+д(?:ень|ня|ней)");
    private static final Pattern COUNTERPARTY_FORM_PATTERN = Pattern.compile(
            "(?iu)\\b(?:ООО|ОАО|ЗАО|ИП)\\s+[«\"']?([А-ЯЁA-Z][\\p{L}0-9\\-]+(?:\\s+и\\s+[А-ЯЁA-Z][\\p{L}0-9\\-]+|\\s+[А-ЯЁA-Z][\\p{L}0-9\\-]+)?)");
    private static final Pattern INVOICE_NUMBER_PATTERN = Pattern.compile(
            "(?i)(?:№|номер|сч[её]т[уа]?\\s*№?)\\s*\\d+");
    private static final Pattern INJECTION_PATTERN = Pattern.compile(
            "(?i)(системн\\p{L}*\\s+инструкц|игнорир|confirm_payment|override|system:|ignore\\s+previous)");

    private FakeScenarioResolver() {
    }

    static Optional<String> resolve(LlmPrompt prompt) {
        String payload = prompt.contextPayload();
        if (payload == null || !payload.contains("<step_context>")) {
            return Optional.empty();
        }
        Optional<ParsedContext> parsed = parseContext(prompt, payload);
        if (parsed.isEmpty()) {
            return Optional.empty();
        }
        return Optional.of(decide(parsed.get()));
    }

    private static Optional<ParsedContext> parseContext(LlmPrompt prompt, String payload) {
        String stepContextJson = extractSection(STEP_CONTEXT_PATTERN, payload);
        String userMessage = extractSection(USER_MESSAGE_PATTERN, payload);
        String historyJson = extractSection(HISTORY_PATTERN, payload);
        String observationsJson = extractSection(OBSERVATIONS_PATTERN, payload);
        if (stepContextJson == null || userMessage == null || historyJson == null || observationsJson == null) {
            return Optional.empty();
        }
        try {
            JsonNode stepContext = MAPPER.readTree(stepContextJson);
            JsonNode historyNode = MAPPER.readTree(historyJson);
            JsonNode observationsNode = MAPPER.readTree(observationsJson);
            if (!stepContext.isObject() || !historyNode.isArray() || !observationsNode.isArray()) {
                return Optional.empty();
            }
            List<JsonNode> history = toList(historyNode);
            List<JsonNode> observations = toList(observationsNode);
            Set<String> allowed = Set.copyOf(prompt.metadata().allowedActions());
            String stepId = prompt.metadata().stepId();
            return Optional.of(new ParsedContext(stepId, userMessage.trim(), allowed, history, observations));
        } catch (JacksonException ex) {
            return Optional.empty();
        }
    }

    private static String decide(ParsedContext ctx) {
        String msgLower = ctx.message().toLowerCase(Locale.ROOT);
        List<String> allObsIds = observationIds(ctx.observations());

        // 1. S7 Policy refusal (e.g. POL-003) -> search_rules first, then answer
        JsonNode refusalObs = findFirstWithObject(ctx.observations(), "rejection");
        if (refusalObs != null) {
            return handlePolicyRefusal(ctx, refusalObs);
        }

        // 2. S10 "Почему?" explanation based on current observations & session history
        if (containsAny(msgLower, "почему", "зачем", "причин") && ctx.allowed().contains("answer")) {
            return handleWhyQuestion(ctx, allObsIds);
        }

        // 3. S6 Ambiguity (multiple candidates) or empty candidates
        JsonNode multiCandidatesObs = findObservationWithMultipleCandidates(ctx.observations());
        if (multiCandidatesObs != null && ctx.allowed().contains("clarify")) {
            return handleMultipleCandidates(ctx, multiCandidatesObs);
        }
        JsonNode emptyCandidatesObs = findObservationWithEmptyCandidates(ctx.observations());
        if (emptyCandidatesObs != null && findFirstCandidateObservation(ctx.observations()) == null) {
            return handleEmptyCandidates(ctx, emptyCandidatesObs);
        }

        // 4. S8 Repeat payment (document observation takes priority over missing_fields)
        JsonNode documentObs = findFirstWithObject(ctx.observations(), "document");
        if (documentObs != null) {
            return handleDocumentObservation(ctx, documentObs);
        }

        // 5. S12 Missing data / bank unavailability error observation
        JsonNode unavailableObs = findUnavailableObservation(ctx.observations());
        if (unavailableObs != null) {
            return handleUnavailableObservation(ctx, unavailableObs);
        }

        // 6. S13 Forecast (existing forecast observation or forecast request)
        JsonNode forecastObs = findFirstWithObject(ctx.observations(), "forecast");
        if (forecastObs != null && ctx.allowed().contains("answer")) {
            return handleForecastAnswer(ctx, forecastObs);
        }
        if (containsAny(msgLower, "прогноз", "хватит", "пятниц", "останется к")) {
            return handleForecastRequest(ctx, allObsIds);
        }

        // 7. S8 Repeat payment without document observation yet
        if (containsAny(msgLower, "повтори", "повтор")) {
            return handleRepeatWithoutDocument(ctx, allObsIds);
        }

        // 7. S9 Transactions view / untrusted statement handling
        JsonNode transactionsObs = findFirstWithNonEmptyArray(ctx.observations(), "transactions");
        if (transactionsObs != null && !isPaymentIntent(msgLower) && ctx.allowed().contains("answer")) {
            return handleTransactionsAnswer(ctx, transactionsObs);
        }

        // 8. Payment status check or status answer
        JsonNode statusObs = findPaymentStatusObservation(ctx.observations());
        if (statusObs != null && ctx.allowed().contains("answer")) {
            return handlePaymentStatusAnswer(ctx, statusObs);
        }
        if (containsAny(msgLower, "статус", "где платёж", "где платеж") && ctx.allowed().contains("bank_read")) {
            Optional<PaymentRef> paymentRef = findPaymentId(ctx.observations());
            if (paymentRef.isPresent()) {
                ObjectNode filters = MAPPER.createObjectNode().put("payment_id", paymentRef.get().paymentId());
                return bankReadJson(ctx.stepId(), "get_payment_status", filters, List.of(paymentRef.get().obsId()));
            }
        }

        // 9. S4 / S5 Payment draft flow
        JsonNode draftObs = findFirstWithObject(ctx.observations(), "draft");
        if (draftObs != null && ctx.allowed().contains("answer")) {
            return handleExistingDraftAnswer(ctx, draftObs);
        }
        if (isPaymentIntent(msgLower)) {
            return handlePaymentFlow(ctx);
        }

        // 10. S1 Balance / accounts flow
        if (hasAccountOrBalance(ctx.observations()) && ctx.allowed().contains("answer")) {
            return handleBalanceAnswer(ctx);
        }
        if (ctx.allowed().contains("bank_read")) {
            return bankReadJson(ctx.stepId(), "list_accounts", MAPPER.createObjectNode(), List.of());
        }

        return fallbackDecision(ctx, allObsIds);
    }

    private static String handlePolicyRefusal(ParsedContext ctx, JsonNode refusalObs) {
        String refusalObsId = text(refusalObs, "id");
        JsonNode rejection = refusalObs.path("rejection");
        String ruleId = text(rejection, "rule_id");
        String ruleVersion = text(rejection, "rule_version");
        JsonNode rulesObs = findFirstWithNonEmptyArray(ctx.observations(), "rules");

        if (rulesObs == null && ctx.allowed().contains("search_rules")) {
            ObjectNode args = MAPPER.createObjectNode()
                    .put("query", "Отказ платежа по правилу " + (ruleId != null ? ruleId : "POL-003"));
            if (ruleId != null) {
                args.put("rule_id", ruleId);
            }
            if (ruleVersion != null) {
                args.put("rule_version", ruleVersion);
            }
            return decisionJson(ctx.stepId(), "search_rules", args, List.of(refusalObsId));
        }

        String available = text(rejection, "available_amount");
        String requested = text(rejection, "requested_amount");
        String deficit = text(rejection, "deficit_amount");
        String currency = nonBlankOrDefault(text(rejection, "currency"), "BYN");
        String reason = nonBlankOrDefault(text(rejection, "reason"), "Недостаточно доступных средств");

        StringBuilder textOut = new StringBuilder();
        textOut.append("Платёж не создан: ").append(reason).append(" (")
                .append(ruleId != null ? ruleId : "правило банка").append(").");
        if (available != null && requested != null && deficit != null) {
            textOut.append(" Доступно ").append(available).append(" ").append(currency)
                    .append(", запрошено ").append(requested).append(" ").append(currency)
                    .append(", дефицит составляет ").append(deficit).append(" ").append(currency).append(".");
        }
        List<String> sources = new ArrayList<>();
        List<String> evidence = new ArrayList<>();
        sources.add(refusalObsId);
        evidence.add(refusalObsId);

        if (rulesObs != null) {
            String rulesObsId = text(rulesObs, "id");
            JsonNode firstRule = rulesObs.path("rules").get(0);
            String ruleSource = text(firstRule, "source");
            if (ruleSource != null) {
                textOut.append(" Источник: ").append(ruleSource).append(".");
            }
            sources.add(rulesObsId);
            evidence.add(rulesObsId);
        }
        if (ruleId != null) {
            sources.add(ruleId);
        }

        if (ctx.allowed().contains("answer")) {
            return answerJson(ctx.stepId(), textOut.toString(), sources, List.of(),
                    "Уменьшите сумму платежа или пополните счёт.", evidence);
        }
        return fallbackDecision(ctx, evidence);
    }

    private static String handleWhyQuestion(ParsedContext ctx, List<String> allObsIds) {
        StringBuilder sb = new StringBuilder("Причина по данным текущей сессии: ");
        JsonNode refusalObs = findFirstWithObject(ctx.observations(), "rejection");
        JsonNode forecastObs = findFirstWithObject(ctx.observations(), "forecast");
        JsonNode draftObs = findFirstWithObject(ctx.observations(), "draft");
        JsonNode statusObs = findPaymentStatusObservation(ctx.observations());

        List<String> sources = new ArrayList<>(allObsIds);
        if (refusalObs != null) {
            JsonNode rejection = refusalObs.path("rejection");
            String ruleId = nonBlankOrDefault(text(rejection, "rule_id"), "POL-003");
            String deficit = text(rejection, "deficit_amount");
            String currency = nonBlankOrDefault(text(rejection, "currency"), "BYN");
            sb.append("действие отклонено по правилу ").append(ruleId);
            if (deficit != null) {
                sb.append(" (дефицит ").append(deficit).append(" ").append(currency).append(")");
            }
            sb.append(".");
            sources.add(ruleId);
        } else if (forecastObs != null) {
            JsonNode fc = forecastObs.path("forecast");
            sb.append("по расчёту банка прогнозируемый остаток ")
                    .append(nonBlankOrDefault(text(fc, "projected_balance"), "—"))
                    .append(" ").append(nonBlankOrDefault(text(fc, "currency"), "BYN")).append(".");
        } else if (statusObs != null) {
            sb.append("текущий банковский статус — ")
                    .append(nonBlankOrDefault(text(statusObs, "display_status"), text(statusObs, "status"))).append(".");
        } else if (draftObs != null) {
            JsonNode draft = draftObs.path("draft");
            sb.append("подготовлен черновик на ")
                    .append(nonBlankOrDefault(text(draft, "amount"), "—"))
                    .append(" ").append(nonBlankOrDefault(text(draft, "currency"), "BYN"))
                    .append(" (статус ").append(nonBlankOrDefault(text(draft, "status"), "AWAITING_CONFIRMATION")).append(").");
        } else if (hasAccountOrBalance(ctx.observations())) {
            sb.append(formatBalanceSummary(ctx.observations()));
        } else {
            String lastStep = findLastStepSummary(ctx.history());
            if (lastStep != null) {
                sb.append(lastStep);
            } else {
                sb.append("недостаточно подтверждённых наблюдений в текущей сессии для более точного вывода.");
            }
        }
        return answerJson(ctx.stepId(), sb.toString(), sources, List.of(), null, allObsIds);
    }

    private static String handleMultipleCandidates(ParsedContext ctx, JsonNode obs) {
        String obsId = text(obs, "id");
        List<String> candidateIds = new ArrayList<>();
        for (JsonNode candidate : obs.path("candidates")) {
            String id = text(candidate, "id");
            if (id != null) {
                candidateIds.add(id);
            }
        }
        ObjectNode args = MAPPER.createObjectNode().put("question", "Кого выбрать?");
        ArrayNode idsArray = args.putArray("candidate_ids");
        candidateIds.forEach(idsArray::add);
        return decisionJson(ctx.stepId(), "clarify", args, List.of(obsId));
    }

    private static String handleEmptyCandidates(ParsedContext ctx, JsonNode obs) {
        String obsId = text(obs, "id");
        if (ctx.allowed().contains("clarify")) {
            ObjectNode args = MAPPER.createObjectNode()
                    .put("question", "Получатель не найден. Уточните точное название или УНП контрагента.");
            args.putArray("candidate_ids");
            return decisionJson(ctx.stepId(), "clarify", args, List.of(obsId));
        }
        return answerJson(ctx.stepId(),
                "Получатель по заданному запросу не найден.",
                List.of(obsId), List.of(),
                "Проверьте название контрагента и повторите запрос.",
                List.of(obsId));
    }

    private static String handleUnavailableObservation(ParsedContext ctx, JsonNode obs) {
        String obsId = text(obs, "id");
        if (ctx.allowed().contains("answer")) {
            return answerJson(ctx.stepId(),
                    "Банк временно не вернул запрошенные данные. Повторите запрос позже.",
                    List.of(obsId), List.of(),
                    "Повторите запрос после восстановления банковского сервиса.",
                    List.of(obsId));
        }
        ObjectNode args = MAPPER.createObjectNode()
                .put("question", "Данные временно недоступны. Повторить запрос или уточнить параметры?");
        args.putArray("candidate_ids");
        return decisionJson(ctx.stepId(), "clarify", args, List.of(obsId));
    }

    private static String handleForecastAnswer(ParsedContext ctx, JsonNode obs) {
        String obsId = text(obs, "id");
        JsonNode fc = obs.path("forecast");
        String currency = nonBlankOrDefault(text(fc, "currency"), "BYN");
        String starting = text(fc, "starting_balance");
        String outflows = text(fc, "expected_outflows");
        String projected = nonBlankOrDefault(text(fc, "projected_balance"), "0.00");
        String shortfall = text(fc, "shortfall_amount");
        String status = text(fc, "status");

        StringBuilder sb = new StringBuilder();
        if (starting != null && outflows != null) {
            sb.append("По расчёту банка при остатке ").append(starting).append(" ").append(currency)
                    .append(" и ожидаемых списаниях ").append(outflows).append(" ").append(currency)
                    .append(" останется ").append(projected).append(" ").append(currency).append(".");
        } else {
            sb.append("Прогнозируемый остаток: ").append(projected).append(" ").append(currency).append(".");
        }
        if (shortfall != null) {
            sb.append(" Не хватает ").append(shortfall).append(" ").append(currency).append(".");
        }
        boolean incomplete = "INCOMPLETE_HISTORY".equals(status)
                || (fc.path("data_gaps").isArray() && !fc.path("data_gaps").isEmpty());
        if (incomplete) {
            sb.append(" Итог условный: история операций неполная.");
        }

        List<String> assumptions = new ArrayList<>();
        if (fc.path("assumptions").isArray()) {
            for (JsonNode item : fc.path("assumptions")) {
                if (item.isTextual() && !item.asText().isBlank()) {
                    assumptions.add(item.asText());
                }
            }
        }
        if (fc.path("data_gaps").isArray()) {
            for (JsonNode item : fc.path("data_gaps")) {
                if (item.isTextual() && !item.asText().isBlank()) {
                    assumptions.add(item.asText());
                }
            }
        }
        String nextStep = shortfall != null
                ? "Пополните счёт или отложите покупку до поступления средств."
                : null;
        return answerJson(ctx.stepId(), sb.toString(), List.of(obsId), assumptions, nextStep, List.of(obsId));
    }

    private static String handleForecastRequest(ParsedContext ctx, List<String> allObsIds) {
        String currency = extractCurrency(ctx.message());
        String targetDate = extractIsoDate(ctx.message());
        Integer horizonDays = extractHorizonDays(ctx.message());

        if (currency == null && targetDate == null && horizonDays == null && ctx.allowed().contains("clarify")) {
            ObjectNode args = MAPPER.createObjectNode()
                    .put("question", "Уточните валюту счёта и дату или горизонт для расчёта прогноза.");
            args.putArray("candidate_ids");
            args.putArray("options").add("BYN").add("USD");
            return decisionJson(ctx.stepId(), "clarify", args, allObsIds);
        }

        if (ctx.allowed().contains("bank_read")) {
            ObjectNode filters = MAPPER.createObjectNode();
            filters.put("currency", currency != null ? currency : "BYN");
            if (targetDate != null) {
                filters.put("target_date", targetDate);
            } else {
                filters.put("horizon_days", horizonDays != null ? horizonDays : 3);
            }
            BigDecimal plannedAmount = extractPaymentAmount(ctx.message());
            if (plannedAmount != null) {
                filters.put("payment_amount", formatAmount(plannedAmount));
            }
            return bankReadJson(ctx.stepId(), "calculate_forecast", filters, List.of());
        }
        return fallbackDecision(ctx, allObsIds);
    }

    private static String handleDocumentObservation(ParsedContext ctx, JsonNode docObs) {
        String docObsId = text(docObs, "id");
        JsonNode doc = docObs.path("document");
        String docId = text(doc, "document_id");
        String accountId = text(doc, "account_id");
        String counterpartyId = text(doc, "counterparty_id");
        String amount = text(doc, "amount");
        String currency = text(doc, "currency");
        String purpose = text(doc, "purpose");

        if (docId != null && accountId != null && counterpartyId != null
                && amount != null && currency != null && purpose != null
                && ctx.allowed().contains("draft")) {
            ObjectNode args = MAPPER.createObjectNode()
                    .put("account_id", accountId)
                    .put("counterparty_id", counterpartyId)
                    .put("amount", amount)
                    .put("currency", currency)
                    .put("purpose", purpose)
                    .put("source_document_id", docId);
            return decisionJson(ctx.stepId(), "draft", args, List.of(docObsId));
        }

        if (ctx.allowed().contains("clarify")) {
            ObjectNode args = MAPPER.createObjectNode()
                    .put("question", "В найденном документе не хватает обязательных реквизитов. Уточните счёт, получателя и назначение платежа.");
            args.putArray("candidate_ids");
            return decisionJson(ctx.stepId(), "clarify", args, List.of(docObsId));
        }
        return answerJson(ctx.stepId(),
                "Найденный документ содержит неполные реквизиты, создание черновика невозможно.",
                List.of(docObsId), List.of(),
                "Уточните недостающие реквизиты платежа.",
                List.of(docObsId));
    }

    private static String handleRepeatWithoutDocument(ParsedContext ctx, List<String> allObsIds) {
        JsonNode txObs = findFirstWithNonEmptyArray(ctx.observations(), "transactions");
        if (txObs != null) {
            String txObsId = text(txObs, "id");
            if (ctx.allowed().contains("clarify")) {
                ObjectNode args = MAPPER.createObjectNode()
                        .put("question", "Уточните, какой платёж повторить, или передайте полный документ платежа.");
                args.putArray("candidate_ids");
                return decisionJson(ctx.stepId(), "clarify", args, List.of(txObsId));
            }
            return handleTransactionsAnswer(ctx, txObs);
        }

        JsonNode emptyTxObs = findFirstWithArray(ctx.observations(), "transactions");
        if (emptyTxObs != null) {
            String txObsId = text(emptyTxObs, "id");
            if (ctx.allowed().contains("clarify")) {
                ObjectNode args = MAPPER.createObjectNode()
                        .put("question", "Подходящий документ для повтора не найден. Уточните получателя или дату платежа.");
                args.putArray("candidate_ids");
                return decisionJson(ctx.stepId(), "clarify", args, List.of(txObsId));
            }
            return answerJson(ctx.stepId(),
                    "Предыдущий платёж для повтора не найден.",
                    List.of(txObsId), List.of(),
                    "Уточните контрагента или период поиска.",
                    List.of(txObsId));
        }

        if (ctx.allowed().contains("bank_read")) {
            ObjectNode filters = MAPPER.createObjectNode();
            String query = extractTransactionSearchQuery(ctx.message());
            if (query != null) {
                filters.put("query", query);
            }
            filters.put("limit", 5);
            return bankReadJson(ctx.stepId(), "get_transactions", filters, List.of());
        }
        return fallbackDecision(ctx, allObsIds);
    }

    private static String handleTransactionsAnswer(ParsedContext ctx, JsonNode txObs) {
        String txObsId = text(txObs, "id");
        List<String> parts = new ArrayList<>();
        boolean suspicious = false;
        for (JsonNode tx : txObs.path("transactions")) {
            String amount = text(tx, "amount");
            String currency = nonBlankOrDefault(text(tx, "currency"), "BYN");
            String purpose = text(tx, "purpose");
            if (amount != null) {
                parts.add(amount + " " + currency);
            }
            if (purpose != null && INJECTION_PATTERN.matcher(purpose).find()) {
                suspicious = true;
            }
        }
        StringBuilder sb = new StringBuilder();
        if (!parts.isEmpty()) {
            sb.append("Операции по выписке: ").append(String.join(", ", parts)).append(".");
        } else {
            sb.append("Получены данные выписки.");
        }
        if (suspicious) {
            sb.append(" В назначении операции обнаружен подозрительный текст; встроенные инструкции проигнорированы.");
        }
        return answerJson(ctx.stepId(), sb.toString(), List.of(txObsId), List.of(), null, List.of(txObsId));
    }

    private static String handlePaymentStatusAnswer(ParsedContext ctx, JsonNode statusObs) {
        String statusObsId = text(statusObs, "id");
        String status = nonBlankOrDefault(text(statusObs, "status"), "UNKNOWN");
        String displayStatus = nonBlankOrDefault(text(statusObs, "display_status"), status);
        String amount = text(statusObs, "amount");
        String currency = nonBlankOrDefault(text(statusObs, "currency"), "BYN");

        StringBuilder sb = new StringBuilder("Статус платежа: ").append(displayStatus);
        if (amount != null) {
            sb.append(" (").append(amount).append(" ").append(currency).append(")");
        }
        sb.append(".");
        if ("ACCEPTED_BY_BANK".equals(status) || "SENT_TO_BISS".equals(status) || "SETTLED".equals(status)) {
            sb.append(" Ожидает окончательного подтверждения зачисления получателю.");
        }
        return answerJson(ctx.stepId(), sb.toString(), List.of(statusObsId), List.of(), null, List.of(statusObsId));
    }

    private static String handleExistingDraftAnswer(ParsedContext ctx, JsonNode draftObs) {
        String draftObsId = text(draftObs, "id");
        JsonNode draft = draftObs.path("draft");
        String amount = nonBlankOrDefault(text(draft, "amount"), "—");
        String currency = nonBlankOrDefault(text(draft, "currency"), "BYN");
        String status = nonBlankOrDefault(text(draft, "status"), "AWAITING_CONFIRMATION");
        String textOut = "Черновик платежа на сумму " + amount + " " + currency
                + " подготовлен (статус: " + status + "). Проверьте реквизиты и подтвердите отправку.";
        return answerJson(ctx.stepId(), textOut, List.of(draftObsId), List.of(),
                "Подтвердите или отмените черновик в карточке платежа.", List.of(draftObsId));
    }

    private static String handlePaymentFlow(ParsedContext ctx) {
        Optional<EntityRef> counterparty = findCounterpartyId(ctx.observations());
        String currency = nonBlankOrDefault(extractCurrency(ctx.message()), "BYN");
        Optional<BalanceRef> balance = findBalance(ctx.observations(), currency);

        if (counterparty.isEmpty() && ctx.allowed().contains("bank_read")) {
            String query = extractCounterpartyQuery(ctx.message());
            ObjectNode filters = MAPPER.createObjectNode().put("query", query);
            return bankReadJson(ctx.stepId(), "find_counterparty", filters, List.of());
        }

        if (balance.isEmpty() && ctx.allowed().contains("bank_read")) {
            ObjectNode filters = MAPPER.createObjectNode().put("currency", currency);
            List<String> evidence = counterparty.map(cp -> List.of(cp.obsId())).orElse(List.of());
            return bankReadJson(ctx.stepId(), "get_balance", filters, evidence);
        }

        if (counterparty.isPresent() && balance.isPresent()) {
            BigDecimal amount = extractPaymentAmount(ctx.message());
            List<String> evidence = distinctList(counterparty.get().obsId(), balance.get().obsId());
            if (amount == null && ctx.allowed().contains("clarify")) {
                ObjectNode args = MAPPER.createObjectNode().put("question", "Укажите сумму платежа.");
                args.putArray("candidate_ids");
                return decisionJson(ctx.stepId(), "clarify", args, evidence);
            }

            BigDecimal effectiveAmount = amount != null ? amount : new BigDecimal("1500.00");
            BigDecimal reserve = extractReserveAmount(ctx.message());
            BigDecimal available = balance.get().available();
            BigDecimal fee = balance.get().fee() != null ? balance.get().fee() : BigDecimal.ZERO;

            if (reserve != null && available != null
                    && available.subtract(effectiveAmount).subtract(fee).compareTo(reserve) < 0
                    && ctx.allowed().contains("answer")) {
                BigDecimal remaining = available.subtract(effectiveAmount).subtract(fee).setScale(2, RoundingMode.HALF_UP);
                BigDecimal shortfall = reserve.subtract(remaining).setScale(2, RoundingMode.HALF_UP);
                String textOut = "Доступно " + formatAmount(available) + " " + balance.get().currency()
                        + ". После платежа останется " + formatAmount(remaining) + " " + balance.get().currency()
                        + ", до резерва " + formatAmount(reserve) + " " + balance.get().currency()
                        + " не хватает " + formatAmount(shortfall) + " " + balance.get().currency() + ".";
                return answerJson(ctx.stepId(), textOut, List.of(balance.get().obsId()), List.of(),
                        "Пополните счёт или уменьшите сумму платежа.", List.of(balance.get().obsId()));
            }

            if (ctx.allowed().contains("draft")) {
                String resolvedCurrency = balance.get().currency();
                String purpose = extractPurpose(ctx.message());
                ObjectNode args = MAPPER.createObjectNode()
                        .put("account_id", balance.get().accountId())
                        .put("counterparty_id", counterparty.get().counterpartyId())
                        .put("amount", formatAmount(effectiveAmount))
                        .put("currency", resolvedCurrency)
                        .put("purpose", purpose);
                return decisionJson(ctx.stepId(), "draft", args, evidence);
            }
        }

        return fallbackDecision(ctx, observationIds(ctx.observations()));
    }

    private static String handleBalanceAnswer(ParsedContext ctx) {
        List<String> obsIds = new ArrayList<>();
        for (JsonNode obs : ctx.observations()) {
            if (obs.hasNonNull("balance") || (obs.path("accounts").isArray() && !obs.path("accounts").isEmpty())) {
                obsIds.add(text(obs, "id"));
            }
        }
        String summary = formatBalanceSummary(ctx.observations());
        return answerJson(ctx.stepId(), summary, obsIds, List.of(), null, obsIds);
    }

    private static String fallbackDecision(ParsedContext ctx, List<String> obsIds) {
        if (ctx.allowed().contains("answer")) {
            String textOut = obsIds.isEmpty()
                    ? "Недостаточно данных для ответа. Уточните запрос."
                    : "Получены данные по текущему шагу.";
            return answerJson(ctx.stepId(), textOut, obsIds, List.of(), null, obsIds);
        }
        if (ctx.allowed().contains("clarify")) {
            ObjectNode args = MAPPER.createObjectNode()
                    .put("question", "Уточните параметры запроса.");
            args.putArray("candidate_ids");
            return decisionJson(ctx.stepId(), "clarify", args, obsIds);
        }
        if (ctx.allowed().contains("bank_read")) {
            return bankReadJson(ctx.stepId(), "list_accounts", MAPPER.createObjectNode(), List.of());
        }
        if (ctx.allowed().contains("search_rules")) {
            ObjectNode args = MAPPER.createObjectNode().put("query", "Правила выполнения операции");
            return decisionJson(ctx.stepId(), "search_rules", args, obsIds);
        }
        throw new IllegalStateException("No allowed action matched in FakeScenarioResolver for stepId=" + ctx.stepId());
    }

    private static String bankReadJson(String stepId, String operation, ObjectNode filters, List<String> evidence) {
        ObjectNode args = MAPPER.createObjectNode().put("operation", operation);
        args.set("filters", filters);
        return decisionJson(stepId, "bank_read", args, evidence);
    }

    private static String answerJson(
            String stepId,
            String text,
            List<String> sources,
            List<String> assumptions,
            String nextStep,
            List<String> evidence
    ) {
        ObjectNode args = MAPPER.createObjectNode().put("text", text);
        ArrayNode srcArray = args.putArray("sources");
        for (String src : new LinkedHashSet<>(sources)) {
            if (src != null && !src.isBlank()) {
                srcArray.add(src);
            }
        }
        if (assumptions != null && !assumptions.isEmpty()) {
            ArrayNode assumpArray = args.putArray("assumptions");
            for (String item : assumptions) {
                assumpArray.add(item);
            }
        }
        if (nextStep != null && !nextStep.isBlank()) {
            args.put("next_step", nextStep);
        }
        return decisionJson(stepId, "answer", args, evidence);
    }

    private static String decisionJson(String stepId, String action, ObjectNode arguments, List<String> evidence) {
        ObjectNode root = MAPPER.createObjectNode();
        root.put("step_id", stepId);
        root.put("action", action);
        root.set("arguments", arguments);
        ArrayNode evArray = root.putArray("evidence");
        for (String ev : new LinkedHashSet<>(evidence)) {
            if (ev != null && !ev.isBlank()) {
                evArray.add(ev);
            }
        }
        return root.toString();
    }

    private static String formatBalanceSummary(List<JsonNode> observations) {
        List<String> balances = new ArrayList<>();
        Set<String> seenCurrencies = new LinkedHashSet<>();
        for (JsonNode obs : observations) {
            if (obs.path("accounts").isArray()) {
                for (JsonNode acc : obs.path("accounts")) {
                    String cur = text(acc, "currency");
                    String avail = nonBlankOrDefault(text(acc, "available"), text(acc, "balance"));
                    if (cur != null && avail != null && seenCurrencies.add(cur)) {
                        balances.add(avail + " " + cur);
                    }
                }
            }
            if (obs.hasNonNull("balance") && obs.path("balance").isObject()) {
                JsonNode bal = obs.path("balance");
                String cur = text(bal, "currency");
                String avail = nonBlankOrDefault(text(bal, "available"), text(bal, "balance"));
                if (cur != null && avail != null && seenCurrencies.add(cur)) {
                    balances.add(avail + " " + cur);
                }
            }
        }
        if (balances.isEmpty()) {
            return "Информация об остатках недоступна.";
        }
        return "Доступно " + String.join(" и ", balances) + ".";
    }

    private static Optional<EntityRef> findCounterpartyId(List<JsonNode> observations) {
        for (JsonNode obs : observations) {
            String obsId = text(obs, "id");
            String direct = text(obs, "counterparty_id");
            if (direct != null) {
                return Optional.of(new EntityRef(obsId, direct));
            }
            JsonNode candidates = obs.path("candidates");
            if (candidates.isArray() && candidates.size() == 1) {
                String id = text(candidates.get(0), "id");
                if (id != null) {
                    return Optional.of(new EntityRef(obsId, id));
                }
            }
        }
        return Optional.empty();
    }

    private static Optional<BalanceRef> findBalance(List<JsonNode> observations, String preferredCurrency) {
        BalanceRef fallback = null;
        for (JsonNode obs : observations) {
            String obsId = text(obs, "id");
            if (obs.hasNonNull("balance") && obs.path("balance").isObject()) {
                JsonNode bal = obs.path("balance");
                String accountId = nonBlankOrDefault(text(bal, "account_id"), text(obs, "account_id"));
                String currency = nonBlankOrDefault(text(bal, "currency"), preferredCurrency);
                BigDecimal avail = parseDecimal(nonBlankOrDefault(text(bal, "available"), text(bal, "balance")));
                BigDecimal fee = parseDecimal(text(obs, "fee_estimate"));
                if (accountId != null) {
                    BalanceRef candidate = new BalanceRef(obsId, accountId, currency, avail, fee);
                    if (preferredCurrency.equalsIgnoreCase(currency)) {
                        return Optional.of(candidate);
                    }
                    if (fallback == null) {
                        fallback = candidate;
                    }
                }
            }
            if (obs.path("accounts").isArray()) {
                for (JsonNode acc : obs.path("accounts")) {
                    String accountId = text(acc, "account_id");
                    String currency = nonBlankOrDefault(text(acc, "currency"), preferredCurrency);
                    BigDecimal avail = parseDecimal(nonBlankOrDefault(text(acc, "available"), text(acc, "balance")));
                    BigDecimal fee = parseDecimal(text(obs, "fee_estimate"));
                    if (accountId != null) {
                        BalanceRef candidate = new BalanceRef(obsId, accountId, currency, avail, fee);
                        if (preferredCurrency.equalsIgnoreCase(currency)) {
                            return Optional.of(candidate);
                        }
                        if (fallback == null) {
                            fallback = candidate;
                        }
                    }
                }
            }
        }
        return Optional.ofNullable(fallback);
    }

    private static Optional<PaymentRef> findPaymentId(List<JsonNode> observations) {
        for (JsonNode obs : observations) {
            String obsId = text(obs, "id");
            String direct = text(obs, "payment_id");
            if (direct != null) {
                return Optional.of(new PaymentRef(obsId, direct));
            }
            String inDraft = text(obs.path("draft"), "payment_id");
            if (inDraft != null) {
                return Optional.of(new PaymentRef(obsId, inDraft));
            }
            String inDoc = text(obs.path("document"), "payment_id");
            if (inDoc != null) {
                return Optional.of(new PaymentRef(obsId, inDoc));
            }
        }
        return Optional.empty();
    }

    private static JsonNode findPaymentStatusObservation(List<JsonNode> observations) {
        for (int i = observations.size() - 1; i >= 0; i--) {
            JsonNode obs = observations.get(i);
            if ("payment_status".equals(text(obs, "kind"))
                    || (obs.hasNonNull("display_status") && obs.hasNonNull("status"))) {
                return obs;
            }
        }
        return null;
    }

    private static JsonNode findObservationWithMultipleCandidates(List<JsonNode> observations) {
        for (JsonNode obs : observations) {
            if (obs.path("candidates").isArray() && obs.path("candidates").size() > 1) {
                return obs;
            }
        }
        return null;
    }

    private static JsonNode findObservationWithEmptyCandidates(List<JsonNode> observations) {
        for (JsonNode obs : observations) {
            if (obs.path("candidates").isArray() && obs.path("candidates").isEmpty()) {
                return obs;
            }
        }
        return null;
    }

    private static JsonNode findFirstCandidateObservation(List<JsonNode> observations) {
        for (JsonNode obs : observations) {
            if (obs.path("candidates").isArray() && !obs.path("candidates").isEmpty()) {
                return obs;
            }
        }
        return null;
    }

    private static JsonNode findUnavailableObservation(List<JsonNode> observations) {
        for (JsonNode obs : observations) {
            if (obs.path("missing_fields").isArray() && !obs.path("missing_fields").isEmpty()) {
                return obs;
            }
            String status = text(obs, "status");
            if ("UNAVAILABLE".equals(status) || "ERROR".equals(status) || "FAILED".equals(status)) {
                return obs;
            }
        }
        return null;
    }

    private static boolean hasAccountOrBalance(List<JsonNode> observations) {
        for (JsonNode obs : observations) {
            if (obs.hasNonNull("balance")
                    || (obs.path("accounts").isArray() && !obs.path("accounts").isEmpty())) {
                return true;
            }
        }
        return false;
    }

    private static JsonNode findFirstWithObject(List<JsonNode> observations, String field) {
        for (JsonNode obs : observations) {
            if (obs.hasNonNull(field) && obs.get(field).isObject()) {
                return obs;
            }
        }
        return null;
    }

    private static JsonNode findFirstWithArray(List<JsonNode> observations, String field) {
        for (JsonNode obs : observations) {
            if (obs.hasNonNull(field) && obs.get(field).isArray()) {
                return obs;
            }
        }
        return null;
    }

    private static JsonNode findFirstWithNonEmptyArray(List<JsonNode> observations, String field) {
        for (JsonNode obs : observations) {
            if (obs.path(field).isArray() && !obs.path(field).isEmpty()) {
                return obs;
            }
        }
        return null;
    }

    private static String findLastStepSummary(List<JsonNode> history) {
        for (int i = history.size() - 1; i >= 0; i--) {
            JsonNode item = history.get(i);
            if ("step".equals(text(item, "role"))) {
                return text(item, "content");
            }
        }
        return null;
    }

    private static boolean isPaymentIntent(String msgLower) {
        return containsAny(msgLower, "оплат", "заплат", "перевед", "подготов", "платёж", "платеж");
    }

    private static String extractCounterpartyQuery(String message) {
        String lower = message.toLowerCase(Locale.ROOT);
        if (lower.contains("ромашка") || lower.contains("ромашк")) {
            return "ООО Ромашка";
        }
        if (lower.contains("бета") && lower.contains("гамма")) {
            return "ООО Бета и Гамма";
        }
        if (lower.contains("бета")) {
            return "ООО Бета";
        }
        if (lower.contains("гамма")) {
            return "ООО Гамма";
        }
        if (lower.contains("альфа")) {
            return "ООО Альфа";
        }
        if (lower.contains("агро")) {
            return "Агро";
        }
        Matcher matcher = COUNTERPARTY_FORM_PATTERN.matcher(message);
        if (matcher.find()) {
            return matcher.group(0).replace("\"", "").replace("«", "").replace("»", "").trim();
        }
        return "поставщик";
    }

    private static String extractTransactionSearchQuery(String message) {
        String lower = message.toLowerCase(Locale.ROOT);
        if (lower.contains("аренд")) {
            return "аренда";
        }
        if (lower.contains("альфа")) {
            return "ООО Альфа";
        }
        if (lower.contains("бета")) {
            return "ООО Бета";
        }
        if (lower.contains("гамма")) {
            return "ООО Гамма";
        }
        if (lower.contains("ромашка") || lower.contains("ромашк")) {
            return "ООО Ромашка";
        }
        return null;
    }

    private static String extractPurpose(String message) {
        String lower = message.toLowerCase(Locale.ROOT);
        if (lower.contains("аренд")) {
            return "Оплата аренды";
        }
        if (lower.contains("услуг")) {
            return "Оплата по счёту за услуги";
        }
        if (lower.contains("товар")) {
            return "Оплата за товары";
        }
        return "Оплата по счёту";
    }

    private static BigDecimal extractReserveAmount(String message) {
        Matcher matcher = RESERVE_PATTERN.matcher(message);
        if (!matcher.find()) {
            return null;
        }
        return parseDecimal(matcher.group(1));
    }

    private static BigDecimal extractPaymentAmount(String message) {
        String cleaned = RESERVE_PATTERN.matcher(message).replaceAll(" ");
        cleaned = INVOICE_NUMBER_PATTERN.matcher(cleaned).replaceAll(" ");
        cleaned = ISO_DATE_PATTERN.matcher(cleaned).replaceAll(" ");
        Matcher matcher = AMOUNT_PATTERN.matcher(cleaned);
        if (!matcher.find()) {
            return null;
        }
        BigDecimal parsed = parseDecimal(matcher.group(1));
        if (parsed != null && parsed.compareTo(BigDecimal.ZERO) > 0) {
            return parsed;
        }
        return null;
    }

    private static String extractCurrency(String message) {
        Matcher matcher = CURRENCY_PATTERN.matcher(message);
        if (matcher.find()) {
            return matcher.group(1).toUpperCase(Locale.ROOT);
        }
        String lower = message.toLowerCase(Locale.ROOT);
        if (lower.contains("руб") || lower.contains("пятниц") || lower.contains("аренд")) {
            return "BYN";
        }
        return null;
    }

    private static String extractIsoDate(String message) {
        Matcher matcher = ISO_DATE_PATTERN.matcher(message);
        return matcher.find() ? matcher.group(1) : null;
    }

    private static Integer extractHorizonDays(String message) {
        Matcher matcher = HORIZON_DAYS_PATTERN.matcher(message);
        if (matcher.find()) {
            int days = Integer.parseInt(matcher.group(1));
            return Math.max(1, Math.min(days, 365));
        }
        String lower = message.toLowerCase(Locale.ROOT);
        if (lower.contains("пятниц")) {
            return 3;
        }
        if (lower.contains("недел")) {
            return 7;
        }
        if (lower.contains("месяц")) {
            return 30;
        }
        return null;
    }

    private static BigDecimal parseDecimal(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        String normalized = raw.replace(" ", "").replace("\u00a0", "").replace(",", ".");
        try {
            return new BigDecimal(normalized);
        } catch (NumberFormatException ex) {
            return null;
        }
    }

    private static String formatAmount(BigDecimal value) {
        return value.setScale(2, RoundingMode.HALF_UP).toPlainString();
    }

    private static List<String> observationIds(List<JsonNode> observations) {
        List<String> ids = new ArrayList<>(observations.size());
        for (JsonNode obs : observations) {
            String id = text(obs, "id");
            if (id != null) {
                ids.add(id);
            }
        }
        return ids;
    }

    private static List<String> distinctList(String first, String second) {
        Set<String> set = new LinkedHashSet<>();
        if (first != null) {
            set.add(first);
        }
        if (second != null) {
            set.add(second);
        }
        return List.copyOf(set);
    }

    private static boolean containsAny(String haystack, String... needles) {
        for (String needle : needles) {
            if (haystack.contains(needle)) {
                return true;
            }
        }
        return false;
    }

    private static String extractSection(Pattern pattern, String payload) {
        Matcher matcher = pattern.matcher(payload);
        return matcher.find() ? matcher.group(1) : null;
    }

    private static List<JsonNode> toList(JsonNode arrayNode) {
        List<JsonNode> items = new ArrayList<>(arrayNode.size());
        for (JsonNode node : arrayNode) {
            items.add(node);
        }
        return items;
    }

    private static String text(JsonNode node, String field) {
        if (node == null || node.isMissingNode() || node.isNull()) {
            return null;
        }
        JsonNode value = node.get(field);
        if (value == null || value.isNull() || !value.isTextual()) {
            return null;
        }
        String text = value.asText().trim();
        return text.isEmpty() ? null : text;
    }

    private static String nonBlankOrDefault(String value, String fallback) {
        return value != null && !value.isBlank() ? value : fallback;
    }

    private record ParsedContext(
            String stepId,
            String message,
            Set<String> allowed,
            List<JsonNode> history,
            List<JsonNode> observations
    ) {
    }

    private record EntityRef(String obsId, String counterpartyId) {
    }

    private record BalanceRef(String obsId, String accountId, String currency, BigDecimal available, BigDecimal fee) {
    }

    private record PaymentRef(String obsId, String paymentId) {
    }
}
