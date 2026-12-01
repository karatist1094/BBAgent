package com.bbagent.agent.step.contract.jackson;

import com.bbagent.agent.step.contract.SearchRulesArguments;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

public final class SearchRulesArgumentsDeserializer extends StrictObjectDeserializer<SearchRulesArguments> {

    private static final Set<String> KNOWN_FIELDS = Set.of("query", "rule_id", "rule_version");

    public SearchRulesArgumentsDeserializer() {
        super(SearchRulesArguments.class, KNOWN_FIELDS);
    }

    @Override
    protected SearchRulesArguments deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) {
        return SearchRulesArguments.builder()
                .query(StrictJsonSupport.readOptionalString(parser, node, "query"))
                .ruleId(StrictJsonSupport.readOptionalString(parser, node, "rule_id"))
                .ruleVersion(StrictJsonSupport.readOptionalString(parser, node, "rule_version"))
                .build();
    }
}
