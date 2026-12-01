package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.DraftArguments;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public final class DraftArgumentsDeserializer extends StrictObjectDeserializer<DraftArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of(
            "account_id",
            "counterparty_id",
            "amount",
            "currency",
            "purpose",
            "execution_date",
            "source_document_id");

    public DraftArgumentsDeserializer() {
        super(DraftArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected DraftArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
        return DraftArguments.builder()
                .accountId(StrictJsonSupport.readOptionalString(parser, node, "account_id"))
                .counterpartyId(StrictJsonSupport.readOptionalString(parser, node, "counterparty_id"))
                .amount(StrictJsonSupport.readOptionalString(parser, node, "amount"))
                .currency(StrictJsonSupport.readOptionalString(parser, node, "currency"))
                .purpose(StrictJsonSupport.readOptionalString(parser, node, "purpose"))
                .executionDate(StrictJsonSupport.readOptionalString(parser, node, "execution_date"))
                .sourceDocumentId(StrictJsonSupport.readOptionalString(parser, node, "source_document_id"))
                .build();
    }
}
