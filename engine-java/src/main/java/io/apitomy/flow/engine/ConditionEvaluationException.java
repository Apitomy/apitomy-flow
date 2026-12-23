package io.apitomy.flow.engine;

public class ConditionEvaluationException extends RuntimeException {
    private final String expression;

    public ConditionEvaluationException(String expression, Throwable cause) {
        super("Failed to evaluate condition: " + expression, cause);
        this.expression = expression;
    }

    /** Creates the failure for an expression that cannot be parsed or is outside the supported subset. */
    ConditionEvaluationException(String expression, ParsedExpression.SyntaxException cause) {
        super("Failed to evaluate condition: " + expression + ": " + cause.getMessage(), cause);
        this.expression = expression;
    }

    /**
     * The condition expression that failed to evaluate.
     */
    public String expression() {
        return expression;
    }
}
