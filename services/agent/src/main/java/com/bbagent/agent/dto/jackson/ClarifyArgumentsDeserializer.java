package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.ClarifyArguments;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public final class ClarifyArgumentsDeserializer extends StrictObjectDeserializer<ClarifyArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of("question", "candidate_ids", "options");

    public ClarifyArgumentsDeserializer() {
        super(ClarifyArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected ClarifyArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
        return ClarifyArguments.builder()
                .question(StrictJsonSupport.readOptionalString(parser, node, "question"))
                .candidateIds(StrictJsonSupport.readOptionalStringList(
                        parser, node, "candidate_ids", ClarifyArguments.class))
                .options(StrictJsonSupport.readOptionalStringList(
                        parser, node, "options", ClarifyArguments.class))
                .build();
    }
}
