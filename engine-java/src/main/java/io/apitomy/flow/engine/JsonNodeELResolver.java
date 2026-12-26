package io.apitomy.flow.engine;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.POJONode;
import jakarta.el.ArrayELResolver;
import jakarta.el.CompositeELResolver;
import jakarta.el.ELContext;
import jakarta.el.ELResolver;
import jakarta.el.ListELResolver;
import jakarta.el.MapELResolver;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

/**
 * Jakarta EL resolver that enables property access on Jackson JsonNode objects,
 * allowing EL expressions like {@code context.payload.pull_request.author.login}
 * to navigate a parsed JSON tree. Scalar nodes are read as plain Java values, whether they are held by a
 * tree or directly by a map, list or array, so this resolver must precede EL's own map, list and array resolvers.
 * A number or boolean used as an object key finds the entry with the same text, because JSON object keys are text.
 * The {@code length} of a list or array node is its number of elements, as it is for a Java array.
 */
public class JsonNodeELResolver extends ELResolver {

    /** The largest number up to which every whole double is exact, 2^53 - 1. */
    private static final long MAX_SAFE_INTEGER = (1L << 53) - 1;

    /** EL's standard container lookups, whose results may be Jackson scalars. */
    private final CompositeELResolver containers = new CompositeELResolver();

    /** Creates a resolver for Jackson trees and for Jackson scalars held by plain containers. */
    public JsonNodeELResolver() {
        containers.add(new MapELResolver());
        containers.add(new ListELResolver());
        containers.add(new ArrayELResolver());
    }

    @Override
    public Object getValue(ELContext context, Object base, Object property) {
        if ("length".equals(property) && (base instanceof List || base instanceof ArrayNode)) {
            context.setPropertyResolved(true);
            return base instanceof List<?> list ? list.size() : ((ArrayNode) base).size();
        }
        if (base instanceof JsonNode node && property != null) {
            context.setPropertyResolved(true);
            if (node instanceof ArrayNode && property instanceof Number index) {
                JsonNode element = node.get(index.intValue());
                return unwrap(element);
            }
            JsonNode child = node.get(keyText(property));
            return unwrap(child);
        }
        if (base instanceof Map<?, ?> map && property != null && !(property instanceof String)) {
            context.setPropertyResolved(true);
            return unwrap(entry(map, property));
        }
        return unwrap(containers.getValue(context, base, property));
    }

    /** Looks up a key that is not text: a host's map may hold the key itself, but JSON object keys are text. */
    private static Object entry(Map<?, ?> map, Object key) {
        Object value = get(map, key);
        return value != null ? value : get(map, keyText(key));
    }

    private static Object get(Map<?, ?> map, Object key) {
        try {
            return map.get(key);
        } catch (ClassCastException e) {
            return null; // a sorted map cannot hold a key of this type
        }
    }

    /** The text of a key as the other engines write it: 42.0 is "42". */
    private static String keyText(Object key) {
        if (key instanceof Double || key instanceof Float || key instanceof BigDecimal) {
            double number = ((Number) key).doubleValue();
            if (number == Math.rint(number) && Math.abs(number) <= MAX_SAFE_INTEGER) {
                return Long.toString((long) number);
            }
        }
        return key.toString();
    }

    @Override
    public Class<?> getType(ELContext context, Object base, Object property) {
        if (base instanceof JsonNode node && property != null) {
            context.setPropertyResolved(true);
            JsonNode child = node.get(keyText(property));
            if (child == null || child.isNull()) return null;
            if (child.isString()) return String.class;
            if (child.isInt() || child.isLong()) return Long.class;
            if (child.isDouble() || child.isFloat()) return Double.class;
            if (child.isBoolean()) return Boolean.class;
            return JsonNode.class;
        }
        return null;
    }

    @Override
    public void setValue(ELContext context, Object base, Object property, Object value) {
    }

    @Override
    public boolean isReadOnly(ELContext context, Object base, Object property) {
        if (base instanceof JsonNode) {
            context.setPropertyResolved(true);
            return true;
        }
        return false;
    }

    @Override
    public Class<?> getCommonPropertyType(ELContext context, Object base) {
        if (base instanceof JsonNode) return String.class;
        return null;
    }

    /**
     * Converts a Jackson null, missing or scalar node to the plain Java value it represents, so that it behaves
     * as it would after a JSON round trip: binary becomes base64 text, and a decimal becomes the double that
     * prints the same number, so that it equals the same literal in an expression. A decimal that no double
     * represents, or that is a whole number, stays a {@link BigDecimal}. A {@link POJONode} yields its payload.
     * Object and array nodes, and values that are not Jackson nodes, are returned as is.
     *
     * @param value the value to convert, possibly {@code null}
     * @return the plain value
     */
    static Object unwrap(Object value) {
        if (!(value instanceof JsonNode node)) return value;
        if (node.isNull() || node.isMissingNode()) return null;
        if (node instanceof POJONode pojo) return unwrap(pojo.getPojo());
        if (node.isString() || node.isBinary()) return node.asString();
        if (node.isBoolean()) return node.booleanValue();
        if (node.isShort()) return node.intValue();
        if (node.isFloat()) return Double.valueOf(node.asString()); // widening would turn 0.1f into 0.10000000149
        if (node.isBigDecimal()) return unwrapDecimal(node.decimalValue());
        if (node.isNumber()) return node.numberValue();
        return node;
    }

    /** The double a decimal is read as after a JSON round trip, unless that would lose digits. */
    private static Number unwrapDecimal(BigDecimal decimal) {
        double value = decimal.doubleValue();
        boolean exact = decimal.scale() != 0 && Double.isFinite(value)
            && BigDecimal.valueOf(value).compareTo(decimal) == 0;
        return exact ? (Number) value : decimal;
    }
}
