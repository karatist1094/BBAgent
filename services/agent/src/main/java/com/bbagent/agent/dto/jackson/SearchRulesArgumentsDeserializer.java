package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.SearchRulesArguments;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public final class SearchRulesArgumentsDeserializer extends StrictObjectDeserializer<SearchRulesArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of("query", "rule_id", "rule_version");

    public SearchRulesArgumentsDeserializer() {
        super(SearchRulesArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected SearchRulesArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
        return SearchRulesArguments.builder()
                .query(StrictJsonSupport.readOptionalString(parser, node, "query"))
                .ruleId(StrictJsonSupport.readOptionalString(parser, node, "rule_id"))
                .ruleVersion(StrictJsonSupport.readOptionalString(parser, node, "rule_version"))
                .build();
    }
}
