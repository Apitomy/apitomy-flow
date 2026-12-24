package io.apitomy.flow.engine;

import jakarta.el.ELContext;
import jakarta.el.ELResolver;
import jakarta.el.FunctionMapper;
import jakarta.el.PropertyNotFoundException;
import jakarta.el.VariableMapper;

import java.util.Map;

/**
 * Evaluates parsed expressions against their root values. Only the operands and branches an operator needs are
 * evaluated. Maps, lists, arrays and Jackson trees are read through {@link JsonNodeELResolver}.
 */
final class ExpressionEvaluator {

    private static final ELResolver VALUES = new JsonNodeELResolver();

    private final Map<String, Object> roots;

    /**
     * @param roots the root values by name; each value may be {@code null}
     */
    ExpressionEvaluator(Map<String, Object> roots) {
        this.roots = roots;
    }

    /**
     * Evaluates a node.
     *
     * @param node the node
     * @return its value; Jackson scalars are returned as plain Java values
     */
    Object evaluate(ParsedExpression.Node node) {
        return switch (node) {
            case ParsedExpression.Literal literal -> literal.value();
            case ParsedExpression.NumberLiteral number -> Operators.numberLiteral(number.text());
            case ParsedExpression.Root root -> root(root.name());
            case ParsedExpression.Access access -> access(access);
            case ParsedExpression.Unary unary -> Operators.unary(unary.operator(), evaluate(unary.operand()));
            case ParsedExpression.Binary binary -> binary(binary);
            case ParsedExpression.Conditional conditional ->
                evaluate(test(conditional.condition()) ? conditional.yes() : conditional.no());
        };
    }

    private Object root(String name) {
        if (!roots.containsKey(name)) {
            throw new PropertyNotFoundException("Unknown identifier '" + name + "' (available here: "
                + String.join(", ", roots.keySet().stream().sorted().toList()) + ")");
        }
        return JsonNodeELResolver.unwrap(roots.get(name));
    }

    /** Reads an entry; a {@code null} base or key gives {@code null}, and the key of a null base is not evaluated. */
    private Object access(ParsedExpression.Access access) {
        Object base = evaluate(access.base());
        Object key = base == null ? null : evaluate(access.key());
        if (key == null) {
            return null;
        }
        ELContext context = new LookupContext();
        Object value = VALUES.getValue(context, base, key);
        if (!context.isPropertyResolved()) {
            throw new PropertyNotFoundException("Cannot read '" + key + "' of a " + base.getClass().getName());
        }
        return value;
    }

    private Object binary(ParsedExpression.Binary binary) {
        return switch (binary.operator()) {
            case "&&" -> test(binary.left()) && test(binary.right());
            case "||" -> test(binary.left()) || test(binary.right());
            default -> Operators.binary(binary.operator(), evaluate(binary.left()), evaluate(binary.right()));
        };
    }

    private boolean test(ParsedExpression.Node node) {
        return Operators.toBoolean(evaluate(node));
    }

    /** The context a resolver reports its result to. */
    private static final class LookupContext extends ELContext {
        @Override
        public ELResolver getELResolver() {
            return VALUES;
        }

        @Override
        public FunctionMapper getFunctionMapper() {
            return null;
        }

        @Override
        public VariableMapper getVariableMapper() {
            return null;
        }
    }
}
