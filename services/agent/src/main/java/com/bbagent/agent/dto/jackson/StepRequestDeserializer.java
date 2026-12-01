package com.bbagent.agent.dto.jackson;

import com.bbagent.agent.dto.HistoryItem;
import com.bbagent.agent.dto.Observation;
import com.bbagent.agent.dto.StepRequest;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.util.Set;

public final class StepRequestDeserializer extends StrictObjectDeserializer<StepRequest> {

    private static final Set<String> KNOWN_FIELDS = Set.of(
            "schema_version",
            "run_id",
            "step_id",
            "trace_id",
            "message",
            "history",
            "observations",
            "allowed_actions");

    public StepRequestDeserializer() {
        super(StepRequest.class, KNOWN_FIELDS);
    }

    @Override
    protected StepRequest deserializeObject(
            JsonParser parser, DeserializationContext context, ObjectNode node) throws IOException {
        return StepRequest.builder()
                .schemaVersion(StrictJsonSupport.readOptionalInteger(parser, node, "schema_version"))
                .runId(StrictJsonSupport.readOptionalString(parser, node, "run_id"))
                .stepId(StrictJsonSupport.readOptionalString(parser, node, "step_id"))
                .traceId(StrictJsonSupport.readOptionalString(parser, node, "trace_id"))
                .message(StrictJsonSupport.readOptionalString(parser, node, "message"))
                .history(StrictJsonSupport.readOptionalObjectList(
                        parser, context, node, "history", HistoryItem.class, StepRequest.class))
                .observations(StrictJsonSupport.readOptionalObjectList(
                        parser, context, node, "observations", Observation.class, StepRequest.class))
                .allowedActions(StrictJsonSupport.readOptionalStringList(
                        parser, node, "allowed_actions", StepRequest.class))
                .build();
    }
}
