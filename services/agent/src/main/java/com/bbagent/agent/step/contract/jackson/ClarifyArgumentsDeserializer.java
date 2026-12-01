package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.ClarifyArguments;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public final class ClarifyArgumentsDeserializer extends StrictObjectDeserializer<ClarifyArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of("question", "candidate_ids", "options");

    public ClarifyArgumentsDeserializer() {
        super(ClarifyArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected ClarifyArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        return ClarifyArguments.builder()
                .question(StrictJsonSupport.readOptionalString(parser, node, "question"))
                .candidateIds(StrictJsonSupport.readOptionalStringList(
                        parser, node, "candidate_ids", ClarifyArguments.class))
                .options(StrictJsonSupport.readOptionalStringList(
                        parser, node, "options", ClarifyArguments.class))
                .build();
    }
}
