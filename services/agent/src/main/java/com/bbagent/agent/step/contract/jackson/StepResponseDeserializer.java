package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.ActionArguments;
import com.bbagent.agent.step.contract.ActionType;
import com.bbagent.agent.step.contract.StepResponse;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.exc.InvalidFormatException;
import tools.jackson.databind.exc.MismatchedInputException;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public final class StepResponseDeserializer extends StrictObjectDeserializer<StepResponse> {

    private static final Set<String> KNOWN_FIELDS = Set.of(
            "step_id",
            "action",
            "arguments",
            "evidence");

    public StepResponseDeserializer() {
        super(StepResponse.class, KNOWN_FIELDS);
    }

    @Override
    protected StepResponse deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        String stepId = StrictJsonSupport.readOptionalString(parser, node, "step_id");
        String rawAction = StrictJsonSupport.readOptionalString(parser, node, "action");
        ActionType action = null;
        if (rawAction != null) {
            action = ActionType.findByValue(rawAction)
                    .orElseThrow(() -> InvalidFormatException.from(
                            parser, "Unknown action: " + rawAction, rawAction, ActionType.class));
        }

        ActionArguments arguments;
        JsonNode argsNode = node.get("arguments");
        if (action == null) {
            if (argsNode != null && !argsNode.isNull()) {
                throw MismatchedInputException.from(
                        parser, StepResponse.class, "Field 'action' is required to parse 'arguments'");
            }
            arguments = null;
        } else {
            arguments = StrictJsonSupport.readOptionalSubObject(
                    parser, context, node, "arguments", action.getArgumentsClass(), StepResponse.class);
        }

        return StepResponse.builder()
                .stepId(stepId)
                .action(action)
                .arguments(arguments)
                .evidence(StrictJsonSupport.readOptionalStringList(parser, node, "evidence", StepResponse.class))
                .build();
    }
}
