package com.bbagent.agent.dto.jackson;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.core.JsonToken;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.exc.InvalidFormatException;
import com.fasterxml.jackson.databind.exc.MismatchedInputException;
import com.fasterxml.jackson.databind.exc.UnrecognizedPropertyException;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

public final class StrictJsonSupport {

    private StrictJsonSupport() {
    }

    public static ObjectNode readObjectNode(
            JsonParser parser, DeserializationContext context, Class<?> targetType) throws IOException {
        JsonToken token = parser.currentToken();
        if (token == null) {
            token = parser.nextToken();
        }
        if (token != JsonToken.START_OBJECT) {
            throw MismatchedInputException.from(parser, targetType, "Expected JSON object");
        }
        JsonNode tree = context.readTree(parser);
        if (!(tree instanceof ObjectNode objectNode)) {
            throw MismatchedInputException.from(parser, targetType, "Expected JSON object");
        }
        return objectNode;
    }

    public static void rejectUnknownFields(
            JsonParser parser, ObjectNode node, Class<?> targetType, Set<String> knownFields) throws IOException {
        Iterator<String> fieldNames = node.fieldNames();
        while (fieldNames.hasNext()) {
            String fieldName = fieldNames.next();
            if (!knownFields.contains(fieldName)) {
                throw UnrecognizedPropertyException.from(
                        parser, targetType, fieldName, new ArrayList<Object>(knownFields));
            }
        }
    }

    public static String readOptionalString(
            JsonParser parser, ObjectNode node, String field) throws IOException {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isTextual()) {
            throw InvalidFormatException.from(
                    parser, "Field '" + field + "' must be a string", value.toString(), String.class);
        }
        return value.asText();
    }

    public static Integer readOptionalInteger(
            JsonParser parser, ObjectNode node, String field) throws IOException {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isIntegralNumber() || !value.canConvertToInt()) {
            throw InvalidFormatException.from(
                    parser, "Field '" + field + "' must be an integer", value.toString(), Integer.class);
        }
        return value.intValue();
    }

    public static Boolean readOptionalBoolean(
            JsonParser parser, ObjectNode node, String field) throws IOException {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isBoolean()) {
            throw InvalidFormatException.from(
                    parser, "Field '" + field + "' must be a boolean", value.toString(), Boolean.class);
        }
        return value.booleanValue();
    }

    public static BigDecimal readOptionalBigDecimal(
            JsonParser parser, ObjectNode node, String field) throws IOException {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isNumber()) {
            throw InvalidFormatException.from(
                    parser, "Field '" + field + "' must be a number", value.toString(), BigDecimal.class);
        }
        return value.decimalValue();
    }

    public static Instant readOptionalInstant(
            JsonParser parser, ObjectNode node, String field) throws IOException {
        String raw = readOptionalString(parser, node, field);
        if (raw == null) {
            return null;
        }
        try {
            return OffsetDateTime.parse(raw).toInstant();
        } catch (DateTimeParseException ex) {
            throw InvalidFormatException.from(
                    parser,
                    "Field '" + field + "' must be a valid ISO-8601 timestamp with timezone",
                    raw,
                    Instant.class);
        }
    }

    public static List<String> readOptionalStringList(
            JsonParser parser, ObjectNode node, String field, Class<?> targetType) throws IOException {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isArray()) {
            throw MismatchedInputException.from(
                    parser, targetType, "Field '" + field + "' must be an array");
        }
        List<String> items = new ArrayList<>(value.size());
        for (JsonNode element : value) {
            if (element == null || element.isNull()) {
                items.add(null);
            } else if (!element.isTextual()) {
                throw InvalidFormatException.from(
                        parser, "Elements of '" + field + "' must be strings", element.toString(), String.class);
            } else {
                items.add(element.asText());
            }
        }
        return Collections.unmodifiableList(items);
    }

    public static <T> List<T> readOptionalObjectList(
            JsonParser parser,
            DeserializationContext context,
            ObjectNode node,
            String field,
            Class<T> elementType,
            Class<?> targetType) throws IOException {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isArray()) {
            throw MismatchedInputException.from(
                    parser, targetType, "Field '" + field + "' must be an array");
        }
        List<T> items = new ArrayList<>(value.size());
        for (JsonNode element : value) {
            if (element == null || element.isNull()) {
                items.add(null);
            } else {
                items.add(context.readTreeAsValue(element, elementType));
            }
        }
        return Collections.unmodifiableList(items);
    }

    public static <T> T readOptionalSubObject(
            JsonParser parser,
            DeserializationContext context,
            ObjectNode node,
            String field,
            Class<T> subType,
            Class<?> targetType) throws IOException {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isObject()) {
            throw MismatchedInputException.from(
                    parser, targetType, "Field '" + field + "' must be a JSON object");
        }
        return context.readTreeAsValue(value, subType);
    }

    public static Map<String, Object> readOptionalObjectMap(
            JsonParser parser, ObjectNode node, String field, Class<?> targetType) throws IOException {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isObject()) {
            throw MismatchedInputException.from(
                    parser, targetType, "Field '" + field + "' must be a JSON object");
        }
        return toUnmodifiableMap((ObjectNode) value);
    }

    public static List<Map<String, Object>> readOptionalMapList(
            JsonParser parser, ObjectNode node, String field, Class<?> targetType) throws IOException {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        if (!value.isArray()) {
            throw MismatchedInputException.from(
                    parser, targetType, "Field '" + field + "' must be an array");
        }
        List<Map<String, Object>> items = new ArrayList<>(value.size());
        for (JsonNode element : value) {
            if (element == null || element.isNull()) {
                items.add(null);
            } else if (!element.isObject()) {
                throw MismatchedInputException.from(
                        parser, targetType, "Elements of '" + field + "' must be JSON objects");
            } else {
                items.add(toUnmodifiableMap((ObjectNode) element));
            }
        }
        return Collections.unmodifiableList(items);
    }

    public static Map<String, Object> toUnmodifiableMap(ObjectNode objectNode) {
        Map<String, Object> map = new LinkedHashMap<>();
        for (Map.Entry<String, JsonNode> entry : objectNode.properties()) {
            map.put(entry.getKey(), toJavaValue(entry.getValue()));
        }
        return Collections.unmodifiableMap(map);
    }

    public static Object toJavaValue(JsonNode node) {
        if (node == null || node.isNull()) {
            return null;
        }
        if (node.isObject()) {
            return toUnmodifiableMap((ObjectNode) node);
        }
        if (node.isArray()) {
            ArrayNode arrayNode = (ArrayNode) node;
            List<Object> list = new ArrayList<>(arrayNode.size());
            for (JsonNode item : arrayNode) {
                list.add(toJavaValue(item));
            }
            return Collections.unmodifiableList(list);
        }
        if (node.isTextual()) {
            return node.asText();
        }
        if (node.isBoolean()) {
            return node.booleanValue();
        }
        if (node.isIntegralNumber()) {
            return node.canConvertToInt() ? node.intValue() : node.longValue();
        }
        if (node.isNumber()) {
            return node.decimalValue();
        }
        return node.asText();
    }
}
