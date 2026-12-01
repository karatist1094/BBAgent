package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.AnswerArguments;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public final class AnswerArgumentsDeserializer extends StrictObjectDeserializer<AnswerArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of("text", "sources", "assumptions", "next_step");

    public AnswerArgumentsDeserializer() {
        super(AnswerArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected AnswerArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
        return AnswerArguments.builder()
                .text(StrictJsonSupport.readOptionalString(parser, node, "text"))
                .sources(StrictJsonSupport.readOptionalStringList(
                        parser, node, "sources", AnswerArguments.class))
                .assumptions(StrictJsonSupport.readOptionalStringList(
                        parser, node, "assumptions", AnswerArguments.class))
                .nextStep(StrictJsonSupport.readOptionalString(parser, node, "next_step"))
                .build();
    }
}
