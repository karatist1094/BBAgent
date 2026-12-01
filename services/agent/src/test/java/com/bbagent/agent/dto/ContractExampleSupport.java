package com.bbagent.agent.dto;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

final class ContractExampleSupport {

    private ContractExampleSupport() {
    }

    static JsonNode loadExample(ObjectMapper objectMapper, String filename) throws IOException {
        Path direct = Path.of("docs", "contract-examples", filename);
        Path fromRoot = Path.of("services", "agent", "docs", "contract-examples", filename);
        Path resolved = Files.exists(direct) ? direct : fromRoot;
        return objectMapper.readTree(Files.readString(resolved));
    }
}
