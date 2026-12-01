package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.BankReadArguments;
import com.bbagent.agent.step.contract.BankReadFilters;
import com.bbagent.agent.step.contract.BankReadOperation;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.exc.InvalidFormatException;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public final class BankReadArgumentsDeserializer extends StrictObjectDeserializer<BankReadArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of("operation", "filters");

    public BankReadArgumentsDeserializer() {
        super(BankReadArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected BankReadArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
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
