package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.BankReadArguments;
import com.bbagent.agent.dto.BankReadFilters;
import com.bbagent.agent.dto.BankReadOperation;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.exc.InvalidFormatException;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public final class BankReadArgumentsDeserializer extends StrictObjectDeserializer<BankReadArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of("operation", "filters");

    public BankReadArgumentsDeserializer() {
        super(BankReadArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected BankReadArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
        String rawOperation = StrictJsonSupport.readOptionalString(parser, node, "operation");
        BankReadOperation operation = null;
        if (rawOperation != null) {
            operation = BankReadOperation.findByValue(rawOperation)
                    .orElseThrow(() -> InvalidFormatException.from(
                            parser,
                            "Unknown bank_read operation: " + rawOperation,
                            rawOperation,
                            BankReadOperation.class));
        }
        return BankReadArguments.builder()
                .operation(operation)
                .filters(StrictJsonSupport.readOptionalSubObject(
                        parser, context, node, "filters", BankReadFilters.class, BankReadArguments.class))
                .build();
    }
}
