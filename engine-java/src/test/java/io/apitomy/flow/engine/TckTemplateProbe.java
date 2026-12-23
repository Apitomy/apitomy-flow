package io.apitomy.flow.engine;

import java.util.List;
import java.util.Map;

/**
 * Test-only bridge exposing the package-private {@link TextTemplate} parser to the TCK adapter. It does not
 * duplicate parsing; a failing expression propagates, because the fallback for it belongs to the call site.
 */
public final class TckTemplateProbe {

    /**
     * One parsed template segment.
     *
     * @param text       literal text or expression source
     * @param expression whether the segment is an expression
     */
    public record ProbeSegment(String text, boolean expression) {
    }

    private TckTemplateProbe() {
    }

    /**
     * Parses a template with the production parser.
     *
     * @param source the template source
     * @return the segments in order
     * @throws IllegalArgumentException when the template is malformed
     */
    public static List<ProbeSegment> segments(String source) {
        return TextTemplate.parse(source).segments().stream()
            .map(segment -> new ProbeSegment(segment.text(), segment.expression()))
            .toList();
    }

    /**
     * Renders a template with the production renderer, resolving each expression against the context.
     *
     * @param source    the template source
     * @param context   the context bean
     * @param evaluator the production evaluator
     * @return the rendered text
     * @throws IllegalArgumentException     when the template is malformed
     * @throws ConditionEvaluationException when an expression fails
     */
    public static String render(String source, Map<String, Object> context, ConditionEvaluator evaluator) {
        return TextTemplate.parse(source).render(expression -> evaluator.resolve(expression, context));
    }
}
