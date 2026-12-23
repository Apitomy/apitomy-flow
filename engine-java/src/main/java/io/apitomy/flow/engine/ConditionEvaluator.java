package io.apitomy.flow.engine;

import jakarta.el.ELProcessor;
import java.util.Map;

public class ConditionEvaluator {

    private final JsonNodeELResolver jsonNodeResolver = new JsonNodeELResolver();

    private ELProcessor createProcessor() {
        ELProcessor processor = new ELProcessor();
        processor.getELManager().addELResolver(jsonNodeResolver);
        return processor;
    }

    public boolean evaluate(String expression, Map<String, Object> context) {
        if (expression == null || expression.isBlank()) {
            return true;
        }
        try {
            ELProcessor processor = createProcessor();
            processor.defineBean("context", context);
            Object result = JsonNodeELResolver.unwrap(processor.eval(expression));
            return Boolean.TRUE.equals(result);
        } catch (Exception e) {
            throw new ConditionEvaluationException(expression, e);
        }
    }

    public boolean evaluate(String expression, Map<String, Object> context, Map<String, Object> event) {
        if (expression == null || expression.isBlank()) {
            return true;
        }
        try {
            ELProcessor processor = createProcessor();
            processor.defineBean("context", context);
            processor.defineBean("event", event);
            Object result = JsonNodeELResolver.unwrap(processor.eval(expression));
            return Boolean.TRUE.equals(result);
        } catch (Exception e) {
            throw new ConditionEvaluationException(expression, e);
        }
    }

    public Object resolve(String expression, Map<String, Object> context) {
        if (expression == null || expression.isBlank()) {
            return null;
        }
        try {
            ELProcessor processor = createProcessor();
            processor.defineBean("context", context);
            return JsonNodeELResolver.unwrap(processor.eval(expression));
        } catch (Exception e) {
            throw new ConditionEvaluationException(expression, e);
        }
    }

    public Object resolve(String expression, Map<String, Object> context, Map<String, Object> event) {
        if (expression == null || expression.isBlank()) {
            return null;
        }
        try {
            ELProcessor processor = createProcessor();
            processor.defineBean("context", context);
            processor.defineBean("event", event);
            return JsonNodeELResolver.unwrap(processor.eval(expression));
        } catch (Exception e) {
            throw new ConditionEvaluationException(expression, e);
        }
    }

    public boolean isValid(String expression) {
        try {
            ELProcessor processor = createProcessor();
            processor.defineBean("context", Map.of());
            processor.getELManager().getExpressionFactory()
                .createValueExpression(processor.getELManager().getELContext(),
                    "${" + expression + "}", Object.class);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    /**
     * Checks whether a text template (literal text with embedded {@code ${...}} expressions, as used by
     * human-task bodies) parses and every embedded expression is syntactically valid EL.
     *
     * @param template the template source
     * @return {@code true} if the template is valid
     */
    public boolean isValidTemplate(String template) {
        try {
            return TextTemplate.parse(template).segments().stream()
                .filter(TextTemplate.Segment::expression)
                .allMatch(segment -> isValid(segment.text()));
        } catch (IllegalArgumentException e) {
            return false;
        }
    }
}
