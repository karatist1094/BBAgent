package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.BankReadFilters;
import com.bbagent.agent.dto.TransactionDirection;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.exc.InvalidFormatException;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public final class BankReadFiltersDeserializer extends StrictObjectDeserializer<BankReadFilters> {

    private static final Set<String> KNOWN_FIELDS = Set.of(
            "account_id",
            "counterparty_id",
            "payment_id",
            "query",
            "currency",
            "target_date",
            "horizon_days",
            "date_from",
            "date_to",
            "direction",
            "min_amount",
            "max_amount",
            "payment_amount",
            "limit",
            "cursor");

    public BankReadFiltersDeserializer() {
        super(BankReadFilters.class, KNOWN_FIELDS);
    }

    @Override
    protected BankReadFilters deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
        String rawDirection = StrictJsonSupport.readOptionalString(parser, node, "direction");
        TransactionDirection direction = null;
        if (rawDirection != null) {
            direction = TransactionDirection.findByValue(rawDirection)
                    .orElseThrow(() -> InvalidFormatException.from(
                            parser,
                            "Invalid direction: " + rawDirection,
                            rawDirection,
                            TransactionDirection.class));
        }
        return BankReadFilters.builder()
                .accountId(StrictJsonSupport.readOptionalString(parser, node, "account_id"))
                .counterpartyId(StrictJsonSupport.readOptionalString(parser, node, "counterparty_id"))
                .paymentId(StrictJsonSupport.readOptionalString(parser, node, "payment_id"))
                .query(StrictJsonSupport.readOptionalString(parser, node, "query"))
                .currency(StrictJsonSupport.readOptionalString(parser, node, "currency"))
                .targetDate(StrictJsonSupport.readOptionalString(parser, node, "target_date"))
                .horizonDays(StrictJsonSupport.readOptionalInteger(parser, node, "horizon_days"))
                .dateFrom(StrictJsonSupport.readOptionalString(parser, node, "date_from"))
                .dateTo(StrictJsonSupport.readOptionalString(parser, node, "date_to"))
                .direction(direction)
                .minAmount(StrictJsonSupport.readOptionalString(parser, node, "min_amount"))
                .maxAmount(StrictJsonSupport.readOptionalString(parser, node, "max_amount"))
                .paymentAmount(StrictJsonSupport.readOptionalString(parser, node, "payment_amount"))
                .limit(StrictJsonSupport.readOptionalInteger(parser, node, "limit"))
                .cursor(StrictJsonSupport.readOptionalString(parser, node, "cursor"))
                .build();
    }
}
