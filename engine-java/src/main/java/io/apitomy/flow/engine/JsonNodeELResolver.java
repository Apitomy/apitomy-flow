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

/**
 * Jakarta EL resolver that enables property access on Jackson JsonNode objects,
 * allowing EL expressions like {@code context.payload.pull_request.author.login}
 * to navigate a parsed JSON tree. Scalar nodes are read as plain Java values, whether they are held by a
 * tree or directly by a map, list or array, so this resolver must precede EL's own map, list and array resolvers.
 */
public class JsonNodeELResolver extends ELResolver {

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
        if (base instanceof JsonNode node && property != null) {
            context.setPropertyResolved(true);
            if (node instanceof ArrayNode && property instanceof Number index) {
                JsonNode element = node.get(index.intValue());
                return unwrap(element);
            }
            JsonNode child = node.get(property.toString());
            return unwrap(child);
        }
        return unwrap(containers.getValue(context, base, property));
    }

    @Override
    public Class<?> getType(ELContext context, Object base, Object property) {
        if (base instanceof JsonNode node && property != null) {
            context.setPropertyResolved(true);
            JsonNode child = node.get(property.toString());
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

    /** EL compares BigDecimals including their scale, so 19.99 as a decimal would not equal the literal 19.99. */
    private static Number unwrapDecimal(BigDecimal decimal) {
        double value = decimal.doubleValue();
        boolean exact = decimal.scale() != 0 && Double.isFinite(value)
            && BigDecimal.valueOf(value).compareTo(decimal) == 0;
        return exact ? (Number) value : decimal;
    }
}
