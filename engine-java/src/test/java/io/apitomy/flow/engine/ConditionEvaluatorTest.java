package io.apitomy.flow.engine;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.POJONode;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.math.BigInteger;
import java.time.DayOfWeek;
import java.time.Duration;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.DoubleAdder;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Tests the condition evaluator used for edge routing decisions,
 * covering equality checks, nested map access, numeric comparisons, boolean
 * logic, null-safe property access, invalid expressions, and event-based evaluation.
 */
class ConditionEvaluatorTest {

    private ConditionEvaluator evaluator;

    @BeforeEach
    void setUp() {
        evaluator = new ConditionEvaluator();
    }

    @Test
    void nullConditionReturnsTrue() {
        assertTrue(evaluator.evaluate(null, Map.of()));
    }

    @Test
    void emptyConditionReturnsTrue() {
        assertTrue(evaluator.evaluate("", Map.of()));
    }

    @Test
    void blankConditionReturnsTrue() {
        assertTrue(evaluator.evaluate("   ", Map.of()));
    }

    @Test
    void simpleEquality() {
        Map<String, Object> context = Map.of("status", "active");
        assertTrue(evaluator.evaluate("context.status == 'active'", context));
        assertFalse(evaluator.evaluate("context.status == 'inactive'", context));
    }

    @Test
    void nestedMapAccess() {
        Map<String, Object> context = Map.of("result", Map.of("status", "affected"));
        assertTrue(evaluator.evaluate("context.result.status == 'affected'", context));
        assertFalse(evaluator.evaluate("context.result.status == 'clean'", context));
    }

    @Test
    void numericComparison() {
        Map<String, Object> context = Map.of("score", 85);
        assertTrue(evaluator.evaluate("context.score > 80", context));
        assertFalse(evaluator.evaluate("context.score > 90", context));
    }

    @Test
    void booleanLogic() {
        Map<String, Object> context = Map.of("a", true, "b", false);
        assertTrue(evaluator.evaluate("context.a && !context.b", context));
        assertFalse(evaluator.evaluate("context.a && context.b", context));
    }

    @Test
    void nullSafeAccess() {
        Map<String, Object> context = Map.of("key", "value");
        assertFalse(evaluator.evaluate("context.missing != null", context));
    }

    @Test
    void invalidExpressionThrows() {
        assertThrows(ConditionEvaluationException.class, () ->
            evaluator.evaluate("this is not valid EL !!!", Map.of()));
    }

    @Test
    void evaluateWithContextAndEvent() {
        Map<String, Object> context = Map.of("repository", "apitomy/axiom");
        Map<String, Object> event = Map.of("repository", "apitomy/axiom", "action", "merged");
        assertTrue(evaluator.evaluate("event.repository == context.repository", context, event));
        assertTrue(evaluator.evaluate("event.action == 'merged'", context, event));
        assertFalse(evaluator.evaluate("event.action == 'closed'", context, event));
    }

    @Test
    void evaluateWithNestedEvent() {
        Map<String, Object> context = Map.of("prNumber", 42);
        Map<String, Object> event = Map.of("pull_request", Map.of("number", 42));
        assertTrue(evaluator.evaluate("event.pull_request.number == context.prNumber", context, event));
    }

    @Test
    void resolveReturnsValue() {
        Map<String, Object> context = Map.of("name", "Alice", "score", 95);
        assertEquals("Alice", evaluator.resolve("context.name", context));
        assertEquals(95, evaluator.resolve("context.score", context));
    }

    @Test
    void resolveNestedValue() {
        Map<String, Object> context = Map.of("loan", Map.of("amount", 50000, "currency", "USD"));
        assertEquals(50000, evaluator.resolve("context.loan.amount", context));
        assertEquals("USD", evaluator.resolve("context.loan.currency", context));
    }

    @Test
    void resolveNullOrBlankReturnsNull() {
        assertNull(evaluator.resolve(null, Map.of()));
        assertNull(evaluator.resolve("", Map.of()));
        assertNull(evaluator.resolve("   ", Map.of()));
    }

    @Test
    void resolveInvalidExpressionThrows() {
        assertThrows(ConditionEvaluationException.class, () ->
            evaluator.resolve("this is not valid !!!", Map.of()));
    }

    @Test
    void resolveWithEventReturnsValueFromEvent() {
        Map<String, Object> context = Map.of("storeId", "s1");
        Map<String, Object> event = Map.of("orderId", "ord-42", "storeId", "s1");
        assertEquals("ord-42", evaluator.resolve("event.orderId", context, event));
    }

    @Test
    void resolveWithEventSupportsNestedFieldAccess() {
        Map<String, Object> event = Map.of("payload", Map.of("customer", Map.of("email", "a@b.com")));
        assertEquals("a@b.com", evaluator.resolve("event.payload.customer.email", Map.of(), event));
    }

    @Test
    void resolveWithEventCanReferenceBothContextAndEvent() {
        Map<String, Object> context = Map.of("prefix", "ORD-");
        Map<String, Object> event = Map.of("id", "42");
        assertEquals("ORD-", evaluator.resolve("context.prefix", context, event));
        assertEquals("42", evaluator.resolve("event.id", context, event));
    }

    @Test
    void resolveWithEventBlankOrNullReturnsNull() {
        Map<String, Object> event = Map.of("orderId", "ord-42");
        assertNull(evaluator.resolve(null, Map.of(), event));
        assertNull(evaluator.resolve("", Map.of(), event));
        assertNull(evaluator.resolve("   ", Map.of(), event));
    }

    @Test
    void resolveWithEventInvalidExpressionThrows() {
        Map<String, Object> event = Map.of("orderId", "ord-42");
        assertThrows(ConditionEvaluationException.class, () ->
            evaluator.resolve("this is not valid !!!", Map.of(), event));
    }

    @Test
    void jacksonObjectNodeNestedAccess() throws Exception {
        ObjectMapper mapper = new JsonMapper();
        JsonNode payload = mapper.readTree("""
            {
                "repository": "apitomy/flow",
                "pull_request": {
                    "number": 42,
                    "author": { "login": "alice" },
                    "merged": true
                },
                "labels": ["bug", "urgent"]
            }
            """);
        Map<String, Object> context = Map.of("eventPayload", payload);

        assertTrue(evaluator.evaluate("context.eventPayload.repository == 'apitomy/flow'", context));
        assertTrue(evaluator.evaluate("context.eventPayload.pull_request.number == 42", context));
        assertTrue(evaluator.evaluate("context.eventPayload.pull_request.author.login == 'alice'", context));
        assertTrue(evaluator.evaluate("context.eventPayload.pull_request.merged", context));
    }

    @Test
    void jacksonArrayAccessBracketNotation() throws Exception {
        ObjectMapper mapper = new JsonMapper();
        JsonNode payload = mapper.readTree("""
            {
                "labels": ["bug", "urgent"]
            }
            """);
        Map<String, Object> context = Map.of("eventPayload", payload);

        // Array elements are accessed via bracket notation, matching standard Jakarta EL.
        assertTrue(evaluator.evaluate("context.eventPayload.labels[0] == 'bug'", context));
        assertTrue(evaluator.evaluate("context.eventPayload.labels[1] == 'urgent'", context));
    }

    @Test
    void jacksonArrayAccessDotNotationUnsupported() throws Exception {
        ObjectMapper mapper = new JsonMapper();
        JsonNode payload = mapper.readTree("""
            {
                "labels": ["bug", "urgent"]
            }
            """);
        Map<String, Object> context = Map.of("eventPayload", payload);

        // Array indices must use bracket notation. Dot notation (arr.0) is not valid
        // Jakarta EL syntax and is rejected at parse time, so it never reaches the resolver.
        assertThrows(ConditionEvaluationException.class,
            () -> evaluator.evaluate("context.eventPayload.labels.0 == 'bug'", context));
    }

    @Test
    void syntaxOutsideTheSubsetIsUnsupported() {
        Map<String, Object> context = Map.of("name", "ann", "a", 1);
        for (String expression : List.of("context.name.toUpperCase()", "x -> x", "[1, 2]", "{'k': 1}", "context.a = 1",
                "context.a; context.name", "context.café")) {
            assertEquals(ExpressionSyntax.UNSUPPORTED, evaluator.classify(expression), expression);
            assertFalse(evaluator.isValid(expression), expression);
            ConditionEvaluationException error = assertThrows(ConditionEvaluationException.class,
                () -> evaluator.resolve(expression, context), expression);
            assertTrue(error.getMessage().contains("Unsupported expression dialect"), error.getMessage());
            assertThrows(ConditionEvaluationException.class,
                () -> evaluator.evaluate(expression, context, Map.of()), expression);
        }
        assertEquals(ExpressionSyntax.INVALID, evaluator.classify("context.a =="));
        assertTrue(evaluator.isValid(" "));
    }

    @Test
    void templatesReportInvalidBeforeUnsupported() {
        assertEquals(ExpressionSyntax.SUPPORTED, evaluator.classifyTemplate("Hi ${context.name}, {braces}"));
        assertEquals(ExpressionSyntax.UNSUPPORTED, evaluator.classifyTemplate("Hi ${context.name.trim()}"));
        assertEquals(ExpressionSyntax.INVALID, evaluator.classifyTemplate("${context.name.trim()} ${1 +}"));
        assertEquals(ExpressionSyntax.INVALID, evaluator.classifyTemplate("Hi ${context.name"));
        assertFalse(evaluator.isValidTemplate("Hi ${context.name.trim()}"));
    }

    @Test
    void onlyContextAndEventAreRootNames() {
        assertTrue(evaluator.isValid("customer.name"));
        for (String expression : List.of("customer", "customer.name", "event", "v0")) {
            assertThrows(ConditionEvaluationException.class, () -> evaluator.resolve(expression, Map.of()), expression);
        }
        assertEquals(1L, evaluator.resolve("true ? 1 : customer", Map.of()));
    }

    /** A host object of the kind a context may carry by reference. */
    private record Customer(String name) {
    }

    @Test
    void hostObjectsAreOpaqueValues() {
        Customer customer = new Customer("ann");
        Map<String, Object> context = new HashMap<>();
        context.put("customer", customer);
        context.put("same", new Customer("ann"));
        context.put("day", DayOfWeek.MONDAY);
        context.put("tree", new POJONode(customer));
        assertSame(customer, evaluator.resolve("context.customer", context));
        assertEquals(true, evaluator.resolve("context.customer == context.same && context.customer != null", context));
        assertEquals(true, evaluator.resolve("context.day == 'MONDAY' && !empty context.customer", context));
        for (String expression : List.of("context.customer.name", "context.customer['name']", "context.day.value",
                "context.tree.name")) {
            assertThrows(ConditionEvaluationException.class, () -> evaluator.resolve(expression, context), expression);
        }
    }

    @Test
    void mapsListsAndArraysAreNavigated() {
        Map<String, Object> context = Map.of("list", List.of(1, Map.of("k", "v")), "array", new int[] {4, 5});
        assertEquals("v", evaluator.resolve("context.list[1].k", context));
        assertEquals(5, evaluator.resolve("context.array[1]", context));
        assertNull(evaluator.resolve("context.list[9]", context));
    }

    @Test
    void objectKeysAreReadAsText() throws Exception {
        String json = """
            {"approvals": {"42": true, "1.5": "half", "true": "yes"}, "id": 42, "real": 42.0, "half": 1.5, "flag": true}
            """;
        Map<String, Object> tree = new HashMap<>();
        new JsonMapper().readTree(json).properties().forEach(entry -> tree.put(entry.getKey(), entry.getValue()));
        @SuppressWarnings("unchecked")
        Map<String, Object> plain = new JsonMapper().readValue(json, Map.class);
        Map<String, Object> sorted = new HashMap<>(plain);
        sorted.put("approvals", new TreeMap<>(Map.of("42", true, "1.5", "half", "true", "yes")));
        for (Map<String, Object> context : List.of(plain, tree, sorted)) {
            assertEquals(true, evaluator.resolve("context.approvals[context.id]", context));
            assertEquals(true, evaluator.resolve("context.approvals[42]", context));
            assertEquals(true, evaluator.resolve("context.approvals[context.real]", context));
            assertEquals("half", evaluator.resolve("context.approvals[context.half]", context));
            assertEquals("yes", evaluator.resolve("context.approvals[context.flag]", context));
            assertNull(evaluator.resolve("context.approvals[7]", context));
        }
    }

    @Test
    void hostMapsMayUseOtherKeys() {
        Map<String, Object> context = Map.of("byId", Map.of(42, "int"), "id", 42);
        assertEquals("int", evaluator.resolve("context.byId[context.id]", context));
        assertNull(evaluator.resolve("context.byId[context.id + 1]", context));
        assertNull(evaluator.resolve("context.byId[7]", Map.of("byId", new TreeMap<>(Map.of(42, "int")))));
        assertNull(evaluator.resolve("context[context.big]", Map.of("big", new BigDecimal("1E+50000000"))));
    }

    @Test
    void stringsAndNamesNeverReadAsSyntax() {
        Map<String, Object> context = Map.of("a", 1, "${context.a}", "key", "true", "word");
        assertEquals("} ${context.a} #{context.a}", evaluator.resolve("'} ${context.a} #{context.a}'", context));
        assertEquals("key", evaluator.resolve("context['${context.a}']", context));
        assertEquals("' += \"", evaluator.resolve("'\\' += \"'", context));
        assertEquals("a\nb\\", evaluator.resolve("'a\\nb\\\\'", context));
        assertEquals("u0041", evaluator.resolve("'\\u0041'", context));
        assertEquals("word", evaluator.resolve("context.true", context));
    }

    @Test
    void numericTextIsANumberNextToOne() {
        Map<String, Object> context = Map.of("total", "149.95", "whole", "10.00", "padded", " 5 ", "blank", "",
            "long", "99999999999999999999", "big", new BigInteger("99999999999999999999"),
            "price", new BigDecimal("19.90"));
        for (String condition : List.of("context.total > 100", "100 < context.total", "context.total <= 150",
                "context.whole == 10", "!(context.whole != 10)", "context.padded == 5", "context.padded * 2 == 10",
                "context.blank == 0", "context.blank + 1 == 1", "context.total + 1 == 150.95", "-context.total < 0",
                "context.long > 1", "context.big == context.long", "context.big > context.total",
                "context.price > context.padded", "'0x1F' == 31", "'1e3' == 1000")) {
            assertEquals(true, evaluator.resolve(condition, context), condition);
        }
        assertEquals(6L, evaluator.resolve("context.padded + 1", context));
        for (String expression : List.of("'abc' > 1", "'1d' > 1", "'NaN' > 1", "'5 5' + 1", "true + 1", "true == 1")) {
            assertThrows(ConditionEvaluationException.class, () -> evaluator.resolve(expression, context), expression);
        }
    }

    @Test
    void textComparedWithTextIsNotANumber() {
        assertEquals(false, evaluator.resolve("'10.00' == '10'", Map.of()));
        assertEquals(true, evaluator.resolve("'10' < '9'", Map.of()));
    }

    @Test
    void operatorsKeepJavaNumberTypes() {
        BigInteger big = new BigInteger("123456789012345678901234567890");
        Map<String, Object> context = Map.of("i", 5, "big", big, "price", new BigDecimal("19.90"));
        Map<String, Object> expected = new HashMap<>();
        expected.put("context.i + 1", 6L);
        expected.put("-context.i", -5);
        expected.put("context.i / 2", 2.5);
        expected.put("context.i % 3", 2L);
        expected.put("context.i * 1.5", 7.5);
        expected.put("context.big + 1", big.add(BigInteger.ONE));
        expected.put("context.big / 10", new BigDecimal("12345678901234567890123456789"));
        expected.put("context.price * 2", new BigDecimal("39.80"));
        expected.put("null + null", 0L);
        expected.put("context.i += 'x'", "5x");
        expected.forEach((expression, value) -> assertEquals(value, evaluator.resolve(expression, context), expression));
    }

    @Test
    void otherNumberTypesKeepTheirFraction() {
        DoubleAdder adder = new DoubleAdder();
        adder.add(2.5);
        Map<String, Object> context = Map.of("adder", adder, "count", new AtomicLong(Long.MAX_VALUE),
            "price", new BigDecimal("10.5"));
        assertEquals(new BigDecimal("13.0"), evaluator.resolve("context.adder + context.price", context));
        assertEquals(new BigDecimal("9223372036854775817.5"), evaluator.resolve("context.count + context.price", context));
    }

    @Test
    void lengthOfAList() {
        Map<String, Object> context = Map.of("items", List.of("a", "b"), "none", List.of(), "array", new int[] {4, 5},
            "object", Map.of("length", "own"), "plain", Map.of("a", 1), "name", "ann", "key", "length");
        for (String condition : List.of("context.items.length == 2", "context.items.length > 0",
                "context['items']['length'] == 2", "context.items[context.key] == 2", "context.none.length == 0",
                "context.array.length == 2", "context.items[context.items.length - 1] == 'b'",
                "context.object.length == 'own'", "context.plain.length == null")) {
            assertEquals(true, evaluator.resolve(condition, context), condition);
        }
        for (String expression : List.of("context.items.size", "context.items.Length", "context.name.length",
                "context.items.length.length")) {
            assertThrows(ConditionEvaluationException.class, () -> evaluator.resolve(expression, context), expression);
        }
    }

    @Test
    void decimalsCompareByValue() {
        Map<String, Object> context = new HashMap<>();
        context.put("total", new BigDecimal("100.00"));
        context.put("price", new BigDecimal("19.99"));
        context.put("same", new BigDecimal("19.990"));
        context.put("zero", new BigDecimal("0.00"));
        context.put("whole", BigInteger.valueOf(100));
        context.put("big", new BigDecimal("1E+23"));
        context.put("id", new BigDecimal(1L << 60));
        context.put("binary", new BigDecimal(0.1));
        context.put("tenth", new BigDecimal("0.1"));
        for (String condition : List.of("context.total == 100", "100 == context.total", "context.total == 100.0",
                "!(context.total != 100)", "context.total <= 100", "context.total == '100'", "context.total == '1e2'",
                "context.total == context.whole", "context.whole == context.total", "context.price == 19.99",
                "19.99 == context.price", "context.price <= 19.99", "context.price >= 19.99", "19.99 <= context.price",
                "!(context.price < 19.99)", "!(context.price > 19.99)", "context.price == '19.990'",
                "context.price == context.same", "context.price < 19.990000000000002", "context.price > 19.989999999999995",
                "context.zero == 0", "context.zero == -0.0", "context.zero >= 0", "context.big == 1e23",
                "context.id == 1152921504606846976", "context.id == 1152921504606846976.0", "context.binary == 0.1",
                "context.zero + 0.1 == 0.1", "context.binary > context.tenth")) {
            assertEquals(true, evaluator.resolve(condition, context), condition);
        }
    }

    @Test
    void decimalsCompareWithInfinityAndHugeExponents() {
        Map<String, Object> context = Map.of("price", new BigDecimal("19.99"), "text", "Infinity",
            "huge", new BigDecimal("1E+999999999"), "sameHuge", new BigDecimal("10E+999999998"),
            "tiny", new BigDecimal("1E-999999999"));
        assertTimeoutPreemptively(Duration.ofSeconds(5), () -> {
            for (String condition : List.of("context.price < 1 / 0", "context.price > -1 / 0", "1 / 0 > context.price",
                    "context.price != 1 / 0", "context.price < context.text", "context.huge < 1 / 0",
                    "context.price != 0 / 0", "context.price < 0 / 0", "context.huge == context.sameHuge",
                    "context.huge == '1e999999999'", "context.huge > 1.7976931348623157e308", "context.huge != 1",
                    "context.tiny > 0", "context.tiny < 4.9e-324", "context.tiny != 0.0",
                    "context.price < '1e999999999'", "context.price > '1e-999999999'")) {
                assertEquals(true, evaluator.resolve(condition, context), condition);
            }
        });
    }

    @Test
    void negativeZeroEqualsZero() {
        Map<String, Object> context = Map.of("text", "-0.00", "number", -0.0);
        for (String condition : List.of("context.text == 0", "context.number == 0", "context.number >= 0",
                "0 <= context.text", "!(context.text < 0)", "0 * -1.5 == 0")) {
            assertEquals(true, evaluator.resolve(condition, context), condition);
        }
    }

    @Test
    void bigNumberArithmeticIsLimited() {
        Map<String, Object> context = Map.of("price", new BigDecimal("19.90"), "big", BigInteger.TEN.pow(30),
            "large", "1e3000", "small", "1e-3000", "decimal", new BigDecimal("1E+3000"),
            "digits", "9".repeat(3000), "integer", BigInteger.TEN.pow(3000), "tiny", Double.MIN_VALUE,
            "max", Double.MAX_VALUE, "list", List.of(1));
        for (String expression : List.of("context.price + context.large", "context.small * context.price",
                "context.big / context.large", "context.decimal - 1", "context.price % context.decimal",
                "context.big + context.digits", "context.integer * 2", "context.integer % 7",
                "context.price > context.digits", "('0x' += context.digits) > 1")) {
            ConditionEvaluationException error = assertThrows(ConditionEvaluationException.class,
                () -> evaluator.resolve(expression, context), expression);
            assertTrue(error.getCause().getMessage().contains("out of range"), expression);
        }
        for (String condition : List.of("context.price < context.large", "context.big < context.large",
                "context.decimal > 1", "context.integer > context.big", "context.large > 1", "-context.decimal < 0",
                "context.big + context.tiny > context.big", "context.big + context.max > context.max",
                "context.list[context.price] == null")) {
            assertEquals(true, evaluator.resolve(condition, context), condition);
        }
    }

    @Test
    void onlyNeededOperandsAreEvaluated() {
        for (String condition : List.of("true || customer", "!(false && customer)", "null[customer] == null",
                "true or 9223372036854775808 > 0", "not empty 'a' and 1 le 2")) {
            assertEquals(true, evaluator.resolve(condition, Map.of()), condition);
        }
        for (String expression : List.of("9223372036854775808", "1 % 0", "null += 'a'", "context < context.a.b.c + 1")) {
            assertThrows(ConditionEvaluationException.class, () -> evaluator.resolve(expression, Map.of()), expression);
        }
    }

    @Test
    void nestingIsLimited() {
        assertEquals(1L, evaluator.resolve("(".repeat(49) + "1" + ")".repeat(49), Map.of()));
        assertEquals(200L, evaluator.resolve("1" + " + 1".repeat(199), Map.of()));
        for (String expression : List.of("(".repeat(50) + "1" + ")".repeat(50), "1" + " + 1".repeat(200),
                "(".repeat(100_000), "-".repeat(100_000) + "1", "context" + ".a".repeat(100_000))) {
            assertEquals(ExpressionSyntax.INVALID, evaluator.classify(expression));
            assertThrows(ConditionEvaluationException.class, () -> evaluator.resolve(expression, Map.of()));
        }
    }
}
