package io.apitomy.flow.engine;

import jakarta.el.CompositeELResolver;
import jakarta.el.ELContext;
import jakarta.el.ELManager;
import jakarta.el.ELResolver;
import jakarta.el.ExpressionFactory;
import jakarta.el.FunctionMapper;
import jakarta.el.ImportHandler;
import jakarta.el.PropertyNotFoundException;
import jakarta.el.VariableMapper;

import java.util.Collections;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;

/**
 * Evaluates and classifies workflow expressions.
 *
 * <p>Expressions use the EL subset shared with the Python engine and the browser simulator: property and index
 * access starting from the {@code context} and {@code event} roots, literals, and arithmetic, comparison, logical,
 * {@code empty}, conditional and {@code +=} operators. An expression outside the subset fails with a
 * {@link ConditionEvaluationException}. Operators and coercions follow Jakarta EL.
 *
 * <p>Maps, lists, arrays and Jackson {@code JsonNode} values can be navigated. Any other host object is an opaque
 * value: it can be returned and compared, but reading a property of it fails.
 */
public class ConditionEvaluator {

    private static final ELResolver VALUES = new JsonNodeELResolver();

    public boolean evaluate(String expression, Map<String, Object> context) {
        return ParsedExpression.isBlank(expression) || Boolean.TRUE.equals(resolve(expression, context));
    }

    public boolean evaluate(String expression, Map<String, Object> context, Map<String, Object> event) {
        return ParsedExpression.isBlank(expression) || Boolean.TRUE.equals(resolve(expression, context, event));
    }

    public Object resolve(String expression, Map<String, Object> context) {
        return resolveWith(expression, Collections.singletonMap("context", context));
    }

    public Object resolve(String expression, Map<String, Object> context, Map<String, Object> event) {
        Map<String, Object> roots = new HashMap<>();
        roots.put("context", context);
        roots.put("event", event);
        return resolveWith(expression, roots);
    }

    private static Object resolveWith(String expression, Map<String, Object> roots) {
        if (ParsedExpression.isBlank(expression)) {
            return null;
        }
        try {
            ParsedExpression parsed = ParsedExpression.parse(expression);
            ExpressionFactory factory = ELManager.getExpressionFactory();
            ELContext context = new ExpressionContext(parsed, roots);
            context.putContext(ExpressionFactory.class, factory);
            return JsonNodeELResolver.unwrap(
                factory.createValueExpression(context, "${" + parsed.source() + "}", Object.class).getValue(context));
        } catch (ParsedExpression.SyntaxException e) {
            throw new ConditionEvaluationException(expression, e);
        } catch (Exception e) {
            throw new ConditionEvaluationException(expression, e);
        }
    }

    /**
     * Classifies an expression without evaluating it. Failures that depend on evaluation, including root names other
     * than {@code context} and {@code event}, are not detected.
     *
     * @param expression the expression; blank or {@code null} is supported
     * @return the classification
     */
    public ExpressionSyntax classify(String expression) {
        if (ParsedExpression.isBlank(expression)) {
            return ExpressionSyntax.SUPPORTED;
        }
        try {
            ParsedExpression.parse(expression);
            return ExpressionSyntax.SUPPORTED;
        } catch (ParsedExpression.SyntaxException e) {
            return e.syntax();
        }
    }

    /**
     * Classifies a text template (literal text with embedded {@code ${...}} expressions, as used by human-task
     * bodies): invalid if it cannot be parsed or any embedded expression is invalid, otherwise unsupported if any
     * embedded expression is.
     *
     * @param template the template source
     * @return the classification
     */
    public ExpressionSyntax classifyTemplate(String template) {
        Set<ExpressionSyntax> found = EnumSet.noneOf(ExpressionSyntax.class);
        try {
            TextTemplate.parse(template).segments().stream()
                .filter(TextTemplate.Segment::expression)
                .forEach(segment -> found.add(classify(segment.text())));
        } catch (IllegalArgumentException e) {
            return ExpressionSyntax.INVALID;
        }
        if (found.contains(ExpressionSyntax.INVALID)) {
            return ExpressionSyntax.INVALID;
        }
        return found.contains(ExpressionSyntax.UNSUPPORTED) ? ExpressionSyntax.UNSUPPORTED : ExpressionSyntax.SUPPORTED;
    }

    /**
     * Checks whether an expression is inside the supported subset; see {@link #classify(String)}.
     *
     * @param expression the expression
     * @return {@code true} if the expression can be evaluated
     */
    public boolean isValid(String expression) {
        return classify(expression) == ExpressionSyntax.SUPPORTED;
    }

    /**
     * Checks whether a text template (literal text with embedded {@code ${...}} expressions, as used by
     * human-task bodies) parses and every embedded expression is inside the supported subset; see
     * {@link #classifyTemplate(String)}.
     *
     * @param template the template source
     * @return {@code true} if the template is valid
     */
    public boolean isValidTemplate(String template) {
        return classifyTemplate(template) == ExpressionSyntax.SUPPORTED;
    }

    /** Resolves the names of one parsed expression; functions, variables and imports do not exist in the subset. */
    private static final class ExpressionContext extends ELContext {
        private final CompositeELResolver resolver = new CompositeELResolver();

        ExpressionContext(ParsedExpression parsed, Map<String, Object> roots) {
            resolver.add(new OperandResolver(parsed, roots));
            resolver.add(VALUES);
        }

        @Override
        public ELResolver getELResolver() {
            return resolver;
        }

        @Override
        public FunctionMapper getFunctionMapper() {
            return null;
        }

        @Override
        public VariableMapper getVariableMapper() {
            return null;
        }

        @Override
        public ImportHandler getImportHandler() {
            return null;
        }
    }

    /** Resolves base-less names to the operands of a parsed expression. */
    private static final class OperandResolver extends ELResolver {
        private final ParsedExpression parsed;
        private final Map<String, Object> roots;

        OperandResolver(ParsedExpression parsed, Map<String, Object> roots) {
            this.parsed = parsed;
            this.roots = roots;
        }

        @Override
        public Object getValue(ELContext context, Object base, Object property) {
            if (base != null) {
                return null;
            }
            context.setPropertyResolved(true);
            return switch (parsed.operand(property.toString())) {
                case ParsedExpression.Text text -> text.value();
                case ParsedExpression.Root root -> {
                    if (!roots.containsKey(root.name())) {
                        throw new PropertyNotFoundException("Unknown identifier '" + root.name()
                            + "' (available here: " + String.join(", ", roots.keySet().stream().sorted().toList()) + ")");
                    }
                    yield roots.get(root.name());
                }
            };
        }

        @Override
        public Class<?> getType(ELContext context, Object base, Object property) {
            return null;
        }

        @Override
        public void setValue(ELContext context, Object base, Object property, Object value) {
        }

        @Override
        public boolean isReadOnly(ELContext context, Object base, Object property) {
            return true;
        }

        @Override
        public Class<?> getCommonPropertyType(ELContext context, Object base) {
            return String.class;
        }
    }
}
