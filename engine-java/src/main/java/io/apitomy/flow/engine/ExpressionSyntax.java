package io.apitomy.flow.engine;

/**
 * Parse-only classification of an expression or text template against the expression subset shared by the Java
 * engine, the Python engine and the browser simulator.
 */
public enum ExpressionSyntax {
    /** The text is inside the subset; it may still fail when evaluated. */
    SUPPORTED,
    /** The text is malformed. */
    INVALID,
    /** The text uses syntax outside the subset, such as method calls, lambdas or collection literals. */
    UNSUPPORTED
}
