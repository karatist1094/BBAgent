package com.bbagent.agent.step.application.context;

import com.bbagent.agent.step.contract.ActionArguments;
import com.bbagent.agent.step.contract.AnswerArguments;
import com.bbagent.agent.step.contract.BankReadArguments;
import com.bbagent.agent.step.contract.BankReadFilters;
import com.bbagent.agent.step.contract.CancelDraftArguments;
import com.bbagent.agent.step.contract.ClarifyArguments;
import com.bbagent.agent.step.contract.DraftArguments;
import com.bbagent.agent.step.contract.SearchRulesArguments;
import com.bbagent.agent.step.contract.StepResponse;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.JsonNodeFactory;
import tools.jackson.databind.node.ObjectNode;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Deterministic per-step/per-run PII tokenizer and detokenizer.
 * Replaces sensitive banking PII with typed placeholders before prompts leave the service boundary
 * and restores original values only after {@code StepDecisionValidator} validates the decision.
 */
public final class PiiTokenizer {

    private static final Pattern IBAN_PATTERN = Pattern.compile(
            "(?i)\\b[A-Z]{2}\\d{2}[A-Z0-9]{10,30}\\b");
    private static final Pattern PAN_PATTERN = Pattern.compile(
            "\\b(?:[2-6]\\d{3}[ -]?\\d{4}[ -]?\\d{4}[ -]?\\d{4}|\\d{4}[ -]\\d{4}[ -]\\d{4}[ -]\\d{4})\\b");
    private static final Pattern EMAIL_PATTERN = Pattern.compile(
            "\\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}\\b");
    private static final Pattern PHONE_PATTERN = Pattern.compile(
            "(?<!\\d)(?:\\+375|\\+7|80)(?:[\\s()-]?\\d){7,11}(?!\\d)");
    private static final Pattern UNP_TEXT_PATTERN = Pattern.compile(
            "(?iu)(УНП|UNP)(\\s*[:№#]?\\s*)(\\d{9})\\b");
    private static final Pattern BIC_TEXT_PATTERN = Pattern.compile(
            "(?iu)(БИК|BIC)(\\s*[:№#]?\\s*)([A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\\b");
    private static final Pattern TOKEN_PATTERN = Pattern.compile(
            "<(?:IBAN|UNP|BIC|PHONE|EMAIL|PAN|CP_NAME)_\\d+>");

    private static final Set<String> PRESERVED_FIELDS = Set.of(
            "id", "account_id", "counterparty_id", "document_id", "rule_id", "rule_version",
            "payment_id", "draft_id", "transaction_id", "command_id", "step_id", "run_id",
            "trace_id", "forecast_id", "candidate_ids", "source_document_id",
            "amount", "balance", "available", "reserved", "currency", "date", "as_of",
            "target_date", "date_from", "date_to", "execution_date", "starting_balance",
            "expected_inflows", "expected_outflows", "projected_balance", "shortfall_amount",
            "min_balance", "fee_estimate", "limit", "horizon_days", "direction", "status",
            "display_status", "kind", "source", "operation", "role"
    );

    private static final Set<String> IBAN_FIELDS = Set.of(
            "iban", "payer_iban", "recipient_iban", "account_number");
    private static final Set<String> UNP_FIELDS = Set.of(
            "unp", "payer_unp", "recipient_unp", "tax_id");
    private static final Set<String> BIC_FIELDS = Set.of(
            "bic", "bik", "payer_bic", "recipient_bic");
    private static final Set<String> PHONE_FIELDS = Set.of(
            "phone", "phone_number", "mobile");
    private static final Set<String> EMAIL_FIELDS = Set.of(
            "email", "e_mail");
    private static final Set<String> PAN_FIELDS = Set.of(
            "pan", "card_number", "card_pan");
    private static final Set<String> CP_NAME_FIELDS = Set.of(
            "counterparty", "counterparty_name", "recipient_name", "payer_name", "client_name", "full_name");

    public TokenMap newTokenMap() {
        return new TokenMap();
    }

    public String tokenizeText(String text, TokenMap map) {
        if (text == null || text.isEmpty()) {
            return text;
        }
        String result = replacePattern(text, IBAN_PATTERN, "IBAN", map);
        result = replacePattern(result, PAN_PATTERN, "PAN", map);
        result = replacePattern(result, EMAIL_PATTERN, "EMAIL", map);
        result = replacePattern(result, PHONE_PATTERN, "PHONE", map);
        result = replaceGroupPattern(result, UNP_TEXT_PATTERN, "UNP", map);
        result = replaceGroupPattern(result, BIC_TEXT_PATTERN, "BIC", map);
        return result;
    }

    public JsonNode tokenizeNode(JsonNode node, TokenMap map) {
        return tokenizeNode(node, map, null, false);
    }

    private JsonNode tokenizeNode(JsonNode node, TokenMap map, String fieldName, boolean insideCandidates) {
        if (node == null || node.isNull()) {
            return node;
        }
        if (node.isObject()) {
            ObjectNode copy = JsonNodeFactory.instance.objectNode();
            node.properties().forEach(entry -> {
                String key = entry.getKey();
                boolean childInCandidates = insideCandidates || "candidates".equals(key);
                copy.set(key, tokenizeNode(entry.getValue(), map, key, childInCandidates));
            });
            return copy;
        }
        if (node.isArray()) {
            ArrayNode copy = JsonNodeFactory.instance.arrayNode(node.size());
            for (JsonNode element : node) {
                copy.add(tokenizeNode(element, map, fieldName, insideCandidates));
            }
            return copy;
        }
        if (node.isString()) {
            String value = node.asString();
            String normalizedField = fieldName == null ? "" : fieldName.toLowerCase(Locale.ROOT);
            if (PRESERVED_FIELDS.contains(normalizedField)) {
                if (IBAN_PATTERN.matcher(value).matches()) {
                    return JsonNodeFactory.instance.stringNode(map.register("IBAN", value));
                }
                return node;
            }
            if (!value.isBlank()) {
                if (IBAN_FIELDS.contains(normalizedField)) {
                    return JsonNodeFactory.instance.stringNode(map.register("IBAN", value));
                }
                if (UNP_FIELDS.contains(normalizedField)) {
                    return JsonNodeFactory.instance.stringNode(map.register("UNP", value));
                }
                if (BIC_FIELDS.contains(normalizedField)) {
                    return JsonNodeFactory.instance.stringNode(map.register("BIC", value));
                }
                if (PHONE_FIELDS.contains(normalizedField)) {
                    return JsonNodeFactory.instance.stringNode(map.register("PHONE", value));
                }
                if (EMAIL_FIELDS.contains(normalizedField)) {
                    return JsonNodeFactory.instance.stringNode(map.register("EMAIL", value));
                }
                if (PAN_FIELDS.contains(normalizedField)) {
                    return JsonNodeFactory.instance.stringNode(map.register("PAN", value));
                }
                if (CP_NAME_FIELDS.contains(normalizedField)
                        || (insideCandidates && "name".equals(normalizedField))) {
                    return JsonNodeFactory.instance.stringNode(map.register("CP_NAME", value));
                }
            }
            return JsonNodeFactory.instance.stringNode(tokenizeText(value, map));
        }
        return node;
    }

    public StepResponse detokenize(StepResponse decision, TokenMap map) {
        if (decision == null || map == null || map.isEmpty()) {
            return decision;
        }
        ActionArguments updatedArgs = switch (decision.getArguments()) {
            case AnswerArguments ans -> AnswerArguments.builder()
                    .text(detokenizeText(ans.getText(), map))
                    .sources(detokenizeList(ans.getSources(), map))
                    .assumptions(detokenizeList(ans.getAssumptions(), map))
                    .nextStep(detokenizeText(ans.getNextStep(), map))
                    .build();
            case ClarifyArguments clar -> ClarifyArguments.builder()
                    .question(detokenizeText(clar.getQuestion(), map))
                    .candidateIds(clar.getCandidateIds())
                    .options(detokenizeList(clar.getOptions(), map))
                    .build();
            case DraftArguments draft -> DraftArguments.builder()
                    .accountId(detokenizeAccountId(draft.getAccountId(), map))
                    .counterpartyId(draft.getCounterpartyId())
                    .amount(draft.getAmount())
                    .currency(draft.getCurrency())
                    .purpose(detokenizeText(draft.getPurpose(), map))
                    .executionDate(draft.getExecutionDate())
                    .sourceDocumentId(draft.getSourceDocumentId())
                    .minBalance(draft.getMinBalance())
                    .build();
            case SearchRulesArguments rules -> SearchRulesArguments.builder()
                    .query(detokenizeText(rules.getQuery(), map))
                    .ruleId(rules.getRuleId())
                    .ruleVersion(rules.getRuleVersion())
                    .build();
            case BankReadArguments read -> {
                BankReadFilters filters = read.getFilters();
                BankReadFilters updatedFilters = BankReadFilters.builder()
                        .accountId(detokenizeAccountId(filters.getAccountId(), map))
                        .counterpartyId(filters.getCounterpartyId())
                        .paymentId(filters.getPaymentId())
                        .query(detokenizeText(filters.getQuery(), map))
                        .currency(filters.getCurrency())
                        .targetDate(filters.getTargetDate())
                        .horizonDays(filters.getHorizonDays())
                        .dateFrom(filters.getDateFrom())
                        .dateTo(filters.getDateTo())
                        .direction(filters.getDirection())
                        .minAmount(filters.getMinAmount())
                        .maxAmount(filters.getMaxAmount())
                        .paymentAmount(filters.getPaymentAmount())
                        .limit(filters.getLimit())
                        .cursor(filters.getCursor())
                        .build();
                yield BankReadArguments.builder()
                        .operation(read.getOperation())
                        .filters(updatedFilters)
                        .build();
            }
            case CancelDraftArguments cancel -> cancel;
            default -> decision.getArguments();
        };
        return StepResponse.builder()
                .stepId(decision.getStepId())
                .action(decision.getAction())
                .arguments(updatedArgs)
                .evidence(decision.getEvidence())
                .build();
    }

    public String detokenizeText(String text, TokenMap map) {
        if (text == null || text.isEmpty() || map == null || map.isEmpty()) {
            return text;
        }
        Matcher matcher = TOKEN_PATTERN.matcher(text);
        StringBuilder sb = new StringBuilder();
        while (matcher.find()) {
            String token = matcher.group();
            String original = map.resolve(token);
            matcher.appendReplacement(sb, Matcher.quoteReplacement(original != null ? original : token));
        }
        matcher.appendTail(sb);
        return sb.toString();
    }

    private String detokenizeAccountId(String id, TokenMap map) {
        if (id == null || !id.startsWith("<IBAN_")) {
            return id;
        }
        String original = map.resolve(id);
        return original == null ? id : original;
    }

    private List<String> detokenizeList(List<String> items, TokenMap map) {
        if (items == null) {
            return null;
        }
        List<String> out = new ArrayList<>(items.size());
        for (String item : items) {
            out.add(detokenizeText(item, map));
        }
        return out;
    }

    private String replacePattern(String text, Pattern pattern, String prefix, TokenMap map) {
        Matcher matcher = pattern.matcher(text);
        StringBuilder sb = new StringBuilder();
        while (matcher.find()) {
            String token = map.register(prefix, matcher.group());
            matcher.appendReplacement(sb, Matcher.quoteReplacement(token));
        }
        matcher.appendTail(sb);
        return sb.toString();
    }

    private String replaceGroupPattern(String text, Pattern pattern, String prefix, TokenMap map) {
        Matcher matcher = pattern.matcher(text);
        StringBuilder sb = new StringBuilder();
        while (matcher.find()) {
            String label = matcher.group(1);
            String sep = matcher.group(2);
            String value = matcher.group(3);
            String token = map.register(prefix, value);
            matcher.appendReplacement(sb, Matcher.quoteReplacement(label + sep + token));
        }
        matcher.appendTail(sb);
        return sb.toString();
    }

    public static final class TokenMap {

        private final Map<String, Integer> counters = new HashMap<>();
        private final Map<String, String> valueToToken = new LinkedHashMap<>();
        private final Map<String, String> tokenToValue = new LinkedHashMap<>();

        String register(String prefix, String rawValue) {
            String key = prefix + ":" + rawValue;
            String existing = valueToToken.get(key);
            if (existing != null) {
                return existing;
            }
            int next = counters.merge(prefix, 1, Integer::sum);
            String token = "<" + prefix + "_" + next + ">";
            valueToToken.put(key, token);
            tokenToValue.put(token, rawValue);
            return token;
        }

        public String resolve(String token) {
            return tokenToValue.get(token);
        }

        public boolean isEmpty() {
            return tokenToValue.isEmpty();
        }

        public int size() {
            return tokenToValue.size();
        }
    }
}
