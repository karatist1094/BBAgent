package com.bbagent.agent.step.application;

import com.bbagent.agent.step.contract.ActionType;
import com.bbagent.agent.step.contract.AnswerArguments;
import com.bbagent.agent.step.contract.BankReadArguments;
import com.bbagent.agent.step.contract.BankReadFilters;
import com.bbagent.agent.step.contract.BankReadOperation;
import com.bbagent.agent.step.contract.Candidate;
import com.bbagent.agent.step.contract.ClarifyArguments;
import com.bbagent.agent.step.contract.DraftArguments;
import com.bbagent.agent.step.contract.Observation;
import com.bbagent.agent.step.contract.SearchRulesArguments;
import com.bbagent.agent.step.contract.StepRequest;
import com.bbagent.agent.step.contract.StepResponse;
import com.bbagent.agent.step.contract.TransactionDirection;

import java.math.BigDecimal;
import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.YearMonth;
import java.time.format.DateTimeParseException;
import java.time.temporal.TemporalAdjusters;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class GroundedBankWorkflow {

    private static final Pattern BALANCE_OVERVIEW = Pattern.compile(
            "(?iuU)^(?:какой у меня баланс|(?:покажи|проверь) (?:мой )?баланс|"
                    + "сколько (?:у меня )?(?:сейчас )?(?:денег|средств)(?: на (?:мо[её]м )?сч[её]те)?)\\s*[?!.]*$");
    private static final Pattern REPEAT_BY_PURPOSE = Pattern.compile(
            "(?iuU)^повтори (последний )?плат[её]ж за (.{1,120}?)[?!.]*$");
    private static final Pattern NAMED_REPEAT = Pattern.compile(
            "(?iuU)^повтори\\h+(последний\\h+)?плат[её]ж\\h+((?:ООО|ИП|ЗАО|ОАО|ЧУП|УП)\\h+.{1,112}?)[.!?]*$");
    private static final Pattern PAYMENT = Pattern.compile(
            "(?iuU)^(?:оплати|заплати)\\h+(?:сч[её]т\\h+)?(.{1,120}?)\\h+на\\h+"
                    + "(\\d{1,12}(?:\\h\\d{3}){0,3}(?:[.,]\\d{1,2})?)\\h+([a-z]{3})\\h+(за\\h+.{1,207})$");
    private static final String MONTH_NAMES = "январь|февраль|март|апрель|май|июнь|июль|август|сентябрь|октябрь|ноябрь|декабрь";
    private static final Pattern TRANSACTION_PERIOD_FOLLOW_UP = Pattern.compile(
            "(?iuU)^(?:а\\h+)?за\\h+(" + MONTH_NAMES + ")(?:\\h+(20[0-9]{2}))?[?!.]*$");
    private static final Pattern TRANSACTION_SEARCH = Pattern.compile(
            "(?iuU)^(?:найди|покажи)\\h+(последн(?:ий|юю)\\h+)?(?:плат[её]ж|операцию)\\h+(?:за|от|с|у|по)\\h+"
                    + "(.{1,120}?)(?:\\h+за\\h+(" + MONTH_NAMES + ")(?:\\h+(20[0-9]{2}))?)?[?!.]*$");
    private static final Pattern FRIDAY_FORECAST = Pattern.compile(
            "(?iuU)^хватит ли денег (?:на плат[её]ж )?(\\d{1,12}(?:[.,]\\d{1,2})?)\\h+([a-z]{3})\\h+к пятнице[?!.]*$");
    private static final Pattern PAYMENT_TO_NAMED_PARTY = Pattern.compile(
            "(?iuU)^(?:оплати|заплати)\\h+(.{1,120}?)\\h+\\d{1,12}(?:\\h+([a-z]{3}))?[?!.]*$");
    private static final Pattern UNSPECIFIED_TRANSFER = Pattern.compile(
            "(?iuU)^(?:переведи|перевести|хочу перевести)\\h+(?:мне\\h+)?(?:денег|деньги)[?!.]*$");
    private static final Pattern AMOUNT_WITHOUT_RECIPIENT = Pattern.compile(
            "(?iuU)^(?:переведи|заплати|оплати)\\h+\\d{1,12}(?:[.,]\\d{1,2})?(?:\\h+[a-z]{3})?[?!.]*$");
    private static final String DOCUMENT_SELECTION = "повтори документ ";
    private static final Pattern EXPLAIN_TRANSACTION = Pattern.compile("(?iuU)^объясни\\h+операцию\\h+([\\w-]{1,120})[.!?]*$");

    private GroundedBankWorkflow() {
    }

    static StepResponse transactionPeriodFollowUp(StepRequest request, StepDecisionValidator decisions) {
        Matcher period = TRANSACTION_PERIOD_FOLLOW_UP.matcher(request.getMessage().strip());
        if (!period.matches()) {
            return null;
        }
        BankReadArguments previous = decisions.previousTransactionSearch(request);
        if (previous == null) {
            return clarify(request, "Какие операции показать за этот месяц?", List.of(), List.of());
        }
        Observation latest = currentObservation(request);
        if (latest != null && latest.getTransactions() != null) {
            return transactionSearchResult(request, latest);
        }

        BankReadFilters original = previous.getFilters();
        int month = List.of(MONTH_NAMES.split("\\|")).indexOf(period.group(1).toLowerCase(Locale.ROOT)) + 1;
        YearMonth range;
        if (period.group(2) != null) {
            range = YearMonth.of(Integer.parseInt(period.group(2)), month);
        } else if (original.getDateFrom() != null) {
            range = YearMonth.of(LocalDate.parse(original.getDateFrom()).getYear(), month);
        } else {
            LocalDate asOf = bankDay(latest);
            if (asOf == null) {
                return latest == null
                        ? read(request, BankReadOperation.LIST_ACCOUNTS, BankReadFilters.builder().build(), List.of())
                        : clarify(request, "Укажите год для этого периода.", List.of(), List.of());
            }
            range = YearMonth.of(asOf.getYear() - (month > asOf.getMonthValue() ? 1 : 0), month);
        }
        BankReadFilters filters = original.toBuilder()
                .dateFrom(range.atDay(1).toString()).dateTo(range.atEndOfMonth().toString()).cursor(null).build();
        return read(request, BankReadOperation.GET_TRANSACTIONS, filters, List.of());
    }

    static StepResponse sharedQueries(StepRequest request) {
        String message = request.getMessage().strip();
        Matcher transaction = EXPLAIN_TRANSACTION.matcher(message);
        if (transaction.matches()) {
            return explainTransaction(request, transaction.group(1));
        }
        if (message.toLowerCase(Locale.ROOT).matches("(?s)^(?:почему|объясни|поясни).*")
                && !request.getObservations().isEmpty()) {
            Observation last = request.getObservations().getLast();
            String commandId = text(last.getAdditionalFields(), "command_id");
            if ("payment_status".equals(last.getKind()) || commandId != null && request.getHistory().stream().anyMatch(item ->
                    item.getStepId() != null && commandId.equals("cmd-" + item.getStepId()))) {
                StepResponse explanation = explainObservation(request, last);
                if (explanation != null) {
                    return explanation;
                }
            }
        }
        Matcher search = TRANSACTION_SEARCH.matcher(message);
        Matcher repeat = NAMED_REPEAT.matcher(message);
        boolean specificSearch = search.matches() && (search.group(1) != null || search.group(3) != null);
        boolean namedRepeat = repeat.matches();
        boolean selectedDocument = message.toLowerCase(Locale.ROOT).startsWith(DOCUMENT_SELECTION);
        if (!specificSearch && !namedRepeat && !selectedDocument) {
            return null;
        }
        Observation latest = currentObservation(request);
        if (latest == null && !request.getObservations().isEmpty() && !selectedDocument
                && (request.getHistory().isEmpty() || !"user".equals(request.getHistory().getLast().getRole()))) {
            return null;
        }
        if (specificSearch) {
            return searchTransactions(request, search, latest);
        }
        if (namedRepeat) {
            return repeatStep(request, repeat.group(2).strip(), repeat.group(1) != null, latest);
        }
        return selectedDocumentStep(request, message.substring(DOCUMENT_SELECTION.length()).strip(), latest);
    }

    private static StepResponse explainTransaction(StepRequest request, String id) {
        for (Observation observation : request.getObservations().reversed()) {
            if (observation.getTransactions() == null) {
                continue;
            }
            for (Map<String, Object> row : observation.getTransactions()) {
                if (List.of("document_id", "transaction_id", "id").stream().anyMatch(field -> id.equals(text(row, field)))) {
                    return answer(request, "Источник — банковская выписка. %s · %s %s · %s. Назначение — «%s»."
                            .formatted(detail(row, "date"), detail(row, "amount"), detail(row, "currency"),
                                    detail(row, "counterparty_name"), detail(row, "purpose")),
                            "Для проверки используйте запись из источника.", observation.getId());
                }
            }
        }
        return null;
    }

    static StepResponse decide(StepRequest request) {
        String message = request.getMessage().strip();
        if (UNSPECIFIED_TRANSFER.matcher(message).matches()) {
            return clarify(request, "Укажите сумму и получателя платежа.", List.of(), List.of());
        }
        if (AMOUNT_WITHOUT_RECIPIENT.matcher(message).matches()) {
            return clarify(request, "Укажите получателя платежа.", List.of(), List.of());
        }
        Matcher payment = PAYMENT.matcher(message);
        Matcher repeat = REPEAT_BY_PURPOSE.matcher(message);
        Observation latest = currentObservation(request);
        Observation lastStored = request.getObservations().isEmpty() ? null : request.getObservations().getLast();
        boolean why = message.toLowerCase(Locale.ROOT).startsWith("почему");
        if (why && isRefusalEvidence(lastStored) || isRefusalEvidence(latest)) {
            StepResponse refusal = insufficientFunds(request, latest, why);
            if (refusal != null) {
                return refusal;
            }
        }
        Matcher search = TRANSACTION_SEARCH.matcher(message);
        if (search.matches()) {
            return searchTransactions(request, search, latest);
        }
        Matcher forecast = FRIDAY_FORECAST.matcher(message);
        if (forecast.matches()) {
            return fridayForecast(request, forecast, latest);
        }
        if (payment.matches() && !payment.group(4).toLowerCase(Locale.ROOT).contains("если")) {
            return paymentStep(request, payment, latest);
        }
        Matcher payee = PAYMENT_TO_NAMED_PARTY.matcher(message);
        if (payee.matches()) {
            return resolveNamedParty(request, payee.group(1).strip(), latest);
        }
        if (repeat.matches()) {
            return repeatStep(request, repeat.group(2).strip(), repeat.group(1) != null, latest);
        }
        if (message.toLowerCase(Locale.ROOT).startsWith(DOCUMENT_SELECTION)) {
            return selectedDocumentStep(request, message.substring(DOCUMENT_SELECTION.length()).strip(), latest);
        }
        if (request.getObservations().isEmpty() && BALANCE_OVERVIEW.matcher(message).matches()) {
            return read(request, BankReadOperation.LIST_ACCOUNTS, BankReadFilters.builder().build(), List.of());
        }
        return null;
    }

    private static StepResponse explainObservation(StepRequest request, Observation observation) {
        Map<String, Object> facts = observation.getAdditionalFields();
        String operation = text(facts, "bank_operation");
        String reason = text(facts, "reason");
        if (operation != null && reason != null) {
            String what = switch (operation) {
                case "Balance" -> "получить данные о счетах и остатках";
                case "Transactions" -> "найти операции или получить платёжный документ";
                case "Forecast" -> "получить расчёт прогноза";
                case "FindCounterparty" -> "найти получателя";
                default -> "выполнить запрошенную банковскую операцию";
            };
            return answer(request, "Не удалось %s. Причина по данным банка: %s.".formatted(what, reason),
                    text(facts, "next_step"), observation.getId());
        }
        String displayStatus = text(facts, "display_status");
        if ("payment_status".equals(observation.getKind()) && displayStatus != null) {
            String message = "По последнему событию банка текущий статус — «" + displayStatus + "».";
            return answer(request, reason == null ? message : message + " Причина по данным банка — " + reason + ".",
                    text(facts, "next_step"), observation.getId());
        }
        if (observation.candidatesOrEmpty().size() > 1) {
            return answer(request, "Банк нашёл несколько подходящих контрагентов. Я запросил выбор, чтобы не подставлять реквизиты другого получателя.",
                    "Выберите получателя из списка.", observation.getId());
        }
        if (observation.getTransactions() != null && observation.getTransactions().isEmpty()) {
            return answer(request, "Банк вернул пустой список по заданным параметрам. Подтверждённой операции для ответа или повтора нет.",
                    "Измените период или название контрагента.", observation.getId());
        }
        if (observation.getForecast() != null) {
            return forecastResult(request, observation);
        }
        if (observation.getTransactions() != null) {
            Map<String, Object> first = observation.getTransactions().getFirst();
            return answer(request, "Я использовал банковскую выписку с фильтрами запроса. В результате %d операций. "
                    .formatted(observation.getTransactions().size())
                    + "Первая запись: %s · %s %s · %s · %s.".formatted(detail(first, "date"),
                    detail(first, "amount"), detail(first, "currency"), detail(first, "counterparty_name"),
                    detail(first, "purpose")), null, observation.getId());
        }
        Map<String, Object> draft = observation.getDraft();
        if (draft != null && text(draft, "recipient") != null && text(draft, "amount") != null) {
            String explanation = "Банк создал черновик для %s на %s %s. Назначение — «%s»."
                    .formatted(detail(draft, "recipient"), detail(draft, "amount"), detail(draft, "currency"), detail(draft, "purpose"));
            if (draft.get("recipient_account_check") instanceof Map<?, ?> check && "CHANGED".equals(check.get("status"))) {
                explanation += " Счёт получателя отличается от счёта в предыдущем исполненном платеже.";
            }
            return answer(request, explanation + " Этот шаг только подготовил документ.", "Сверьте реквизиты в карточке.", observation.getId());
        }
        return null;
    }

    private static StepResponse resolveNamedParty(StepRequest request, String payee, Observation latest) {
        if (latest == null) {
            return read(request, BankReadOperation.FIND_COUNTERPARTY, BankReadFilters.builder().query(payee).build(), List.of());
        }
        List<String> candidates = latest.candidatesOrEmpty().stream().map(Candidate::getId).toList();
        return candidates.size() < 2 ? null : clarify(request, "Какого контрагента выбрать?",
                candidates, List.of(latest.getId()));
    }

    static StepResponse clarify(StepRequest request, String question, List<String> candidates,
                                        List<String> evidence) {
        if (!request.isActionAllowed(ActionType.CLARIFY)) {
            return null;
        }
        return StepResponse.builder().stepId(request.getStepId()).action(ActionType.CLARIFY)
                .arguments(ClarifyArguments.builder().question(question).candidateIds(candidates).build())
                .evidence(evidence).build();
    }

    private static StepResponse searchTransactions(StepRequest request, Matcher search, Observation latest) {
        String query = search.group(2).strip();
        if (query.isBlank()) {
            return null;
        }
        if (latest != null && latest.getTransactions() != null) {
            return transactionSearchResult(request, latest);
        }
        BankReadFilters.BankReadFiltersBuilder filters = BankReadFilters.builder().query(query)
                .limit(search.group(1) == null ? 5 : 1);
        String monthName = search.group(3);
        if (monthName != null) {
            LocalDate asOf = bankDay(latest);
            String specifiedYear = search.group(4);
            if (specifiedYear == null && asOf == null) {
                return latest == null ? read(request, BankReadOperation.LIST_ACCOUNTS,
                        BankReadFilters.builder().build(), List.of()) : null;
            }
            int month = List.of(MONTH_NAMES.split("\\|")).indexOf(monthName.toLowerCase(Locale.ROOT)) + 1;
            int year = specifiedYear == null
                    ? asOf.getYear() - (month > asOf.getMonthValue() ? 1 : 0) : Integer.parseInt(specifiedYear);
            YearMonth range = YearMonth.of(year, month);
            filters.dateFrom(range.atDay(1).toString()).dateTo(range.atEndOfMonth().toString());
        }
        return read(request, BankReadOperation.GET_TRANSACTIONS, filters.build(),
                latest == null ? List.of() : List.of(latest.getId()));
    }

    static StepResponse transactionSearchResult(StepRequest request, Observation latest) {
        List<Map<String, Object>> rows = latest.getTransactions();
        if (rows.isEmpty()) {
            return answer(request, "По заданным параметрам операции не найдены.",
                    "Измените период или название контрагента.", latest.getId());
        }
        List<String> descriptions = rows.stream().limit(5).map(row ->
                "%s · %s %s · %s · %s (документ %s)".formatted(
                        detail(row, "date"), detail(row, "amount"), detail(row, "currency"),
                        detail(row, "counterparty_name"), detail(row, "purpose"), detail(row, "document_id"))).toList();
        return answer(request, String.join("\n", descriptions), null, latest.getId());
    }

    private static StepResponse fridayForecast(StepRequest request, Matcher forecast, Observation latest) {
        String currency = forecast.group(2).toUpperCase(Locale.ROOT);
        if (latest == null) {
            return read(request, BankReadOperation.LIST_ACCOUNTS,
                    BankReadFilters.builder().currency(currency).build(), List.of());
        }
        if (latest.getForecast() != null) {
            return forecastResult(request, latest);
        }
        LocalDate asOf = bankDay(latest);
        String accountId = debitAccount(latest, currency);
        if (asOf == null || accountId == null) {
            return null;
        }
        return read(request, BankReadOperation.CALCULATE_FORECAST,
                BankReadFilters.builder().accountId(accountId).currency(currency)
                        .targetDate(asOf.with(TemporalAdjusters.nextOrSame(DayOfWeek.FRIDAY)).toString())
                        .paymentAmount(forecast.group(1).replace(',', '.')).build(), List.of(latest.getId()));
    }

    static StepResponse forecastResult(StepRequest request, Observation observation) {
        Map<String, Object> forecast = observation.getForecast();
        String expected = text(forecast, "projected_balance");
        String currency = text(forecast, "currency");
        if (expected == null || currency == null) {
            return answer(request, "Для числового прогноза не хватает данных банка.",
                    "Проверьте доступность остатков и будущих списаний.", observation.getId());
        }
        String message = ("К %s прогнозируется %s %s. По данным банка: начальный остаток %s %s, "
                + "поступления %s %s, списания %s %s.").formatted(detail(forecast, "target_date"), expected, currency,
                detail(forecast, "starting_balance"), currency, detail(forecast, "expected_inflows"), currency,
                detail(forecast, "expected_outflows"), currency);
        String shortfall = text(forecast, "shortfall_amount");
        String guidance = shortfall != null && shortfall.matches("\\d+(?:\\.\\d+)?") && new BigDecimal(shortfall).signum() > 0
                ? "Для запрошенного платежа не хватает %s %s по данным прогноза.".formatted(shortfall, currency) : null;
        return answer(request, message, guidance, observation.getId());
    }

    private static LocalDate bankDay(Observation observation) {
        if (observation == null) {
            return null;
        }
        String asOf = text(observation.getAdditionalFields(), "as_of");
        try {
            return asOf == null ? null : LocalDate.parse(asOf);
        } catch (DateTimeParseException ex) {
            return null;
        }
    }

    private static StepResponse answer(StepRequest request, String message, String nextStep, String observationId) {
        if (!request.isActionAllowed(ActionType.ANSWER)) {
            return null;
        }
        return StepResponse.builder().stepId(request.getStepId()).action(ActionType.ANSWER)
                .arguments(AnswerArguments.builder().text(message).nextStep(nextStep).sources(List.of(observationId)).build())
                .evidence(List.of(observationId)).build();
    }

    private static String detail(Map<String, Object> fields, String field) {
        String value = text(fields, field);
        return value == null ? "нет данных" : value;
    }

    private static StepResponse paymentStep(StepRequest request, Matcher payment, Observation latest) {
        String payee = payment.group(1).strip();
        String currency = payment.group(3).toUpperCase(Locale.ROOT);
        String purpose = payment.group(4).strip();
        BigDecimal amount = new BigDecimal(payment.group(2).replaceAll("\\h", "").replace(',', '.'));
        return paymentStep(request, payee, currency, purpose, amount, latest);
    }

    static StepResponse intakePayment(StepRequest request, PaymentIntake.Details details) {
        return paymentStep(request, details.recipient(), details.currency(), details.purpose(),
                details.decimalAmount(), currentObservation(request));
    }

    private static StepResponse paymentStep(StepRequest request, String payee, String currency, String purpose,
                                            BigDecimal amount, Observation latest) {
        if (amount != null && amount.signum() <= 0) {
            return clarify(request, PaymentIntake.POSITIVE_AMOUNT_QUESTION, List.of(), List.of());
        }
        if (payee == null || payee.isBlank()) {
            String question = amount == null ? PaymentIntake.AMOUNT_AND_RECIPIENT_QUESTION
                    : currency == null ? PaymentIntake.PAYMENT_DETAILS : PaymentIntake.RECIPIENT_QUESTION;
            return clarify(request, question, List.of(), List.of());
        }
        if (latest == null) {
            return read(request, BankReadOperation.FIND_COUNTERPARTY, BankReadFilters.builder().query(payee).build(), List.of());
        }
        if ("counterparty_candidates".equals(latest.getKind())) {
            List<String> candidates = latest.candidatesOrEmpty().stream().map(Candidate::getId).toList();
            List<String> evidence = List.of(latest.getId());
            if (candidates.isEmpty()) {
                return answer(request, PaymentIntake.NOT_FOUND + payee + "». Черновик не создан.",
                        "Проверьте написание или укажите другого получателя.", latest.getId());
            }
            if (candidates.size() > 1) {
                return clarify(request, PaymentIntake.CHOOSE_QUESTION, candidates, evidence);
            }
            if (amount == null) {
                return clarify(request, PaymentIntake.AMOUNT_QUESTION, List.of(), evidence);
            }
            if (currency == null) {
                return clarify(request, PaymentIntake.CURRENCY_QUESTION, List.of(), evidence);
            }
            if (currency.isEmpty()) {
                return clarify(request, PaymentIntake.RUBLES_QUESTION, List.of(), evidence);
            }
            if (purpose == null) {
                return clarify(request, PaymentIntake.PURPOSE_QUESTION, List.of(), evidence);
            }
            return read(request, BankReadOperation.GET_BALANCE, BankReadFilters.builder().currency(currency).build(), evidence);
        }
        if (amount == null || currency == null || currency.isEmpty() || purpose == null) {
            return null;
        }
        String accountId = debitAccount(latest, currency);
        if (accountId == null) {
            if (latest.getAccounts() != null && latest.getAccounts().stream()
                    .noneMatch(account -> currency.equals(text(account, "currency")))) {
                return answer(request, "Банк не вернул счёт списания в валюте " + currency + ". Черновик не создан.",
                        "Проверьте доступные счета или укажите другую валюту.", latest.getId());
            }
            return null;
        }
        for (Observation candidate : request.getObservations().reversed()) {
            if ("counterparty_candidates".equals(candidate.getKind())
                    && candidate.candidatesOrEmpty().size() == 1 && belongsToRun(request, candidate)) {
                return draft(request, DraftArguments.builder().accountId(accountId)
                        .counterpartyId(candidate.candidatesOrEmpty().getFirst().getId())
                        .amount(amount.setScale(2).toPlainString()).currency(currency).purpose(purpose).build(),
                        List.of(candidate.getId(), latest.getId()));
            }
        }
        return null;
    }

    private static String debitAccount(Observation observation, String currency) {
        if (observation.getBalance() != null && currency.equals(text(observation.getBalance(), "currency"))) {
            return text(observation.getBalance(), "account_id");
        }
        if (observation.getAccounts() == null) {
            return null;
        }
        List<Map<String, Object>> accounts = observation.getAccounts().stream()
                .filter(account -> currency.equals(text(account, "currency")))
                .toList();
        if (accounts.size() == 1) {
            return text(accounts.getFirst(), "account_id");
        }
        List<Map<String, Object>> preferred = accounts.stream()
                .filter(account -> Boolean.TRUE.equals(account.get("preferred_for_debit")))
                .toList();
        return preferred.size() == 1 ? text(preferred.getFirst(), "account_id") : null;
    }

    private static StepResponse repeatStep(StepRequest request, String query, boolean latestRequested, Observation latest) {
        if (latest == null) {
            return read(request, BankReadOperation.GET_TRANSACTIONS, BankReadFilters.builder()
                    .query(query)
                    .direction(TransactionDirection.DEBIT).limit(5).build(), List.of());
        }
        if (latest.getDocument() != null) {
            return draftFromDocument(request, latest);
        }
        if (latest.getTransactions() == null) {
            return null;
        }
        List<Map<String, Object>> candidates = latest.getTransactions().stream()
                .filter(row -> "debit".equals(text(row, "direction")))
                .filter(row -> text(row, "document_id") != null && text(row, "date") != null)
                .sorted(Comparator.comparing((Map<String, Object> row) -> text(row, "date")).reversed())
                .toList();
        if (candidates.isEmpty()) {
            return answer(request, "Исходящий платёж по запросу не найден.",
                    "Проверьте получателя или подготовьте новый платёж с указанием суммы и назначения.", latest.getId());
        }
        if (candidates.size() > 1 && (!latestRequested
                || text(candidates.get(0), "date").equals(text(candidates.get(1), "date")))) {
            List<String> documentIds = candidates.stream().map(row -> text(row, "document_id")).distinct().toList();
            return clarify(request, "Какой платёж повторить?", documentIds, List.of(latest.getId()));
        }
        return readDocument(request, text(candidates.getFirst(), "document_id"), latest.getId());
    }

    private static StepResponse selectedDocumentStep(StepRequest request, String documentId, Observation latest) {
        if (latest != null && latest.getDocument() != null) {
            return documentId.equals(text(latest.getDocument(), "document_id"))
                    ? draftFromDocument(request, latest) : null;
        }
        for (Observation observation : request.getObservations().reversed()) {
            if (observation.getTransactions() != null && observation.getTransactions().stream()
                    .anyMatch(row -> documentId.equals(text(row, "document_id")) && "debit".equals(text(row, "direction")))) {
                return readDocument(request, documentId, observation.getId());
            }
        }
        return null;
    }

    private static StepResponse draftFromDocument(StepRequest request, Observation observation) {
        Map<String, Object> document = observation.getDocument();
        if (List.of("account_id", "counterparty_id", "amount", "currency", "purpose", "document_id")
                .stream().anyMatch(field -> text(document, field) == null)) {
            return null;
        }
        return draft(request, DraftArguments.builder()
                .accountId(text(document, "account_id")).counterpartyId(text(document, "counterparty_id"))
                .amount(text(document, "amount")).currency(text(document, "currency"))
                .purpose(text(document, "purpose")).sourceDocumentId(text(document, "document_id")).build(),
                List.of(observation.getId()));
    }

    private static boolean isRefusalEvidence(Observation observation) {
        return observation != null && (observation.getRejection() != null || observation.getRules() != null);
    }

    private static StepResponse insufficientFunds(StepRequest request, Observation latest, boolean why) {
        List<Observation> observations = request.getObservations().reversed();
        Observation refusal = observations.stream()
                .filter(observation -> observation.getRejection() != null)
                .filter(observation -> why || belongsToRun(request, observation))
                .findFirst().orElse(null);
        if (refusal == null) {
            return null;
        }
        Map<String, Object> rejection = refusal.getRejection();
        String ruleId = text(rejection, "rule_id");
        String available = text(rejection, "available_amount");
        String requested = text(rejection, "requested_amount");
        String deficit = text(rejection, "deficit_amount");
        String currency = text(rejection, "currency");
        if (!"POL-003".equals(ruleId) || available == null || requested == null || deficit == null || currency == null) {
            return null;
        }
        if (!why && latest == refusal && request.isActionAllowed(ActionType.SEARCH_RULES)) {
            return StepResponse.builder().stepId(request.getStepId()).action(ActionType.SEARCH_RULES)
                    .arguments(SearchRulesArguments.builder().query("Недостаточно доступных средств POL-003")
                            .ruleId(ruleId).ruleVersion(text(rejection, "rule_version")).build())
                    .evidence(List.of(refusal.getId())).build();
        }
        if (!request.isActionAllowed(ActionType.ANSWER)) {
            return null;
        }
        List<String> evidence = new ArrayList<>(List.of(refusal.getId()));
        observations.stream()
                .filter(observation -> observation.getRules() != null && observation.getRules().stream()
                        .anyMatch(rule -> ruleId.equals(text(rule, "rule_id"))))
                .findFirst().ifPresent(observation -> evidence.add(observation.getId()));
        String reason = text(rejection, "reason");
        String answer = "Платёж не создан (%s). %s. Доступно %s %s, запрошено %s %s, дефицит %s %s."
                .formatted(ruleId, reason == null ? "Операция отклонена по правилу банка" : reason,
                        available, currency, requested, currency, deficit, currency);
        return StepResponse.builder().stepId(request.getStepId()).action(ActionType.ANSWER)
                .arguments(AnswerArguments.builder().text(answer).sources(List.of(ruleId, refusal.getId()))
                        .nextStep("Уменьшите сумму платежа или пополните счёт.").build())
                .evidence(evidence).build();
    }

    private static Observation currentObservation(StepRequest request) {
        if (request.getHistory().isEmpty() || request.getObservations().isEmpty()) {
            return null;
        }
        String stepId = request.getHistory().getLast().getStepId();
        Observation observation = request.getObservations().getLast();
        return stepId != null && ("cmd-" + stepId).equals(text(observation.getAdditionalFields(), "command_id"))
                ? observation : null;
    }

    private static boolean belongsToRun(StepRequest request, Observation observation) {
        String command = text(observation.getAdditionalFields(), "command_id");
        return command != null && command.startsWith("cmd-" + request.getRunId() + "-s");
    }

    private static StepResponse readDocument(StepRequest request, String documentId, String evidence) {
        return read(request, BankReadOperation.GET_TRANSACTIONS,
                BankReadFilters.builder().paymentId(documentId).build(), List.of(evidence));
    }

    private static StepResponse read(StepRequest request, BankReadOperation operation, BankReadFilters filters,
                                     List<String> evidence) {
        if (!request.isActionAllowed(ActionType.BANK_READ)) {
            return null;
        }
        return StepResponse.builder().stepId(request.getStepId()).action(ActionType.BANK_READ)
                .arguments(BankReadArguments.builder().operation(operation).filters(filters).build())
                .evidence(evidence).build();
    }

    private static StepResponse draft(StepRequest request, DraftArguments arguments, List<String> evidence) {
        if (!request.isActionAllowed(ActionType.DRAFT)) {
            return null;
        }
        return StepResponse.builder().stepId(request.getStepId()).action(ActionType.DRAFT)
                .arguments(arguments).evidence(evidence).build();
    }

    private static String text(Map<String, Object> fields, String key) {
        return fields != null && fields.get(key) instanceof String value && !value.isBlank() ? value : null;
    }
}
