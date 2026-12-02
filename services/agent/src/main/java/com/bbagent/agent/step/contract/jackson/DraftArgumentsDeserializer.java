package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.DraftArguments;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public final class DraftArgumentsDeserializer extends StrictObjectDeserializer<DraftArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of(
            "account_id",
            "counterparty_id",
            "amount",
            "currency",
            "purpose",
            "execution_date",
            "source_document_id",
            "min_balance");

    public DraftArgumentsDeserializer() {
        super(DraftArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected DraftArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        return DraftArguments.builder()
                .accountId(StrictJsonSupport.readOptionalString(parser, node, "account_id"))
                .counterpartyId(StrictJsonSupport.readOptionalString(parser, node, "counterparty_id"))
                .amount(StrictJsonSupport.readOptionalString(parser, node, "amount"))
                .currency(StrictJsonSupport.readOptionalString(parser, node, "currency"))
                .purpose(StrictJsonSupport.readOptionalString(parser, node, "purpose"))
                .executionDate(StrictJsonSupport.readOptionalString(parser, node, "execution_date"))
                .sourceDocumentId(StrictJsonSupport.readOptionalString(parser, node, "source_document_id"))
                .minBalance(StrictJsonSupport.readOptionalString(parser, node, "min_balance"))
                .build();
    }
}
