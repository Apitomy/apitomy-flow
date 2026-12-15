"""Expression parity cases migrated from ConditionEvaluatorTest (Java) and elEvaluator.test.ts (browser).

The browser tests mirror the Java ones one for one, so each case maps both sources. ``evaluate`` assertions
check the strict condition result; ``resolve`` assertions check the typed value. Invalid sources must be
classified ``invalid`` with an expression error and neither a value nor a condition. Null expression
sources (``evaluate(null)``/``resolve(null)``) have no JSON command form and stay native.
"""
from lib import *

J = "engine-java/src/test/java/io/apitomy/flow/engine/ConditionEvaluatorTest.java#ConditionEvaluatorTest."
U = "ui/src/simulation/elEvaluator.test.ts#"
UE = U + "evaluateCondition — parity with ConditionEvaluatorTest > "
UR = U + "resolveExpression — parity with ConditionEvaluatorTest > "
UC = U + "EL coercion and keyword operators > "
UV = U + "isValidExpression > "
COMMON = ["expression-common-v1"]


def expr(cid, source, context=None, event=None):
    c = {"id": cid, "op": "expression", "source": source}
    if context is not None:
        c["context"] = context
    if event is not None:
        c["event"] = event
    return c


def condition(cid, value):
    return [eq(cid, "/classification", "supported"), eq(cid, "/condition", value), absent(cid, "/error")]


def value(cid, v):
    return [eq(cid, "/classification", "supported"), eq(cid, "/value", {"kind": "json", "value": v}),
            absent(cid, "/error")]


def invalid(cid):
    return [eq(cid, "/classification", "invalid"), has(cid, "/error", {"category": "expression"}),
            absent(cid, "/value"), absent(cid, "/condition")]


def conditions(slug, rows, sources, context=None, event=None, description=None):
    """One case with one command per (source, expected condition) row."""
    program = [expr(f"c{i}", source, context, event) for i, (source, _) in enumerate(rows)]
    assertions = flat([condition(f"c{i}", expected) for i, (_, expected) in enumerate(rows)])
    return case(f"expression.parity.{slug}", COMMON, program, assertions, description=description,
                provenance=sources)


def values(slug, rows, sources, context=None, event=None, description=None):
    program = [expr(f"r{i}", source, context, event) for i, (source, _) in enumerate(rows)]
    assertions = flat([value(f"r{i}", expected) for i, (_, expected) in enumerate(rows)])
    return case(f"expression.parity.{slug}", COMMON, program, assertions, description=description,
                provenance=sources)


def cases():
    cs = []
    cs.append(case("expression.parity.empty-and-blank-conditions-are-true", COMMON,
                   [expr("empty", ""), expr("blank", "   ")],
                   flat(condition("empty", True), condition("blank", True),
                        eq("empty", "/value", {"kind": "json", "value": None}),
                        eq("blank", "/value", {"kind": "json", "value": None})),
                   description="Empty and blank sources are true conditions and resolve to null.",
                   provenance=[J + "emptyConditionReturnsTrue", J + "blankConditionReturnsTrue",
                               J + "resolveNullOrBlankReturnsNull", UE + "empty condition returns true",
                               UE + "blank condition returns true", UR + "resolve null or blank returns null"]))
    cs.append(case("expression.parity.empty-and-blank-with-event-resolve-to-null", COMMON,
                   [expr("empty", "", {}, {"orderId": "ord-42"}), expr("blank", "   ", {}, {"orderId": "ord-42"})],
                   flat(value("empty", None), value("blank", None)),
                   provenance=[J + "resolveWithEventBlankOrNullReturnsNull"]))
    cs.append(conditions("simple-equality", [("context.status == 'active'", True), ("context.status == 'inactive'", False)],
                         [J + "simpleEquality", UE + "simple equality"], {"status": "active"}))
    cs.append(conditions("nested-map-access", [("context.result.status == 'affected'", True),
                                               ("context.result.status == 'clean'", False)],
                         [J + "nestedMapAccess", UE + "nested map access"], {"result": {"status": "affected"}}))
    cs.append(conditions("numeric-comparison", [("context.score > 80", True), ("context.score > 90", False)],
                         [J + "numericComparison", UE + "numeric comparison"], {"score": 85}))
    cs.append(conditions("boolean-logic", [("context.a && !context.b", True), ("context.a && context.b", False)],
                         [J + "booleanLogic", UE + "boolean logic"], {"a": True, "b": False}))
    cs.append(conditions("missing-key-is-null", [("context.missing != null", False)],
                         [J + "nullSafeAccess", UE + "null-safe access (missing key is null)"], {"key": "value"}))
    cs.append(case("expression.parity.invalid-expressions", COMMON,
                   [expr("evaluate", "this is not valid EL !!!"), expr("resolve", "this is not valid !!!"),
                    expr("withEvent", "this is not valid !!!", {}, {"orderId": "ord-42"})],
                   flat(invalid("evaluate"), invalid("resolve"), invalid("withEvent")),
                   description="Malformed sources are rejected as invalid syntax for conditions and value resolution.",
                   provenance=[J + "invalidExpressionThrows", J + "resolveInvalidExpressionThrows",
                               J + "resolveWithEventInvalidExpressionThrows", UE + "invalid expression throws",
                               UR + "resolve invalid expression throws"]))
    cs.append(conditions("context-and-event", [("event.repository == context.repository", True),
                                               ("event.action == 'merged'", True), ("event.action == 'closed'", False)],
                         [J + "evaluateWithContextAndEvent", UE + "evaluate with context and event"],
                         {"repository": "apitomy/axiom"}, {"repository": "apitomy/axiom", "action": "merged"}))
    cs.append(conditions("nested-event", [("event.pull_request.number == context.prNumber", True)],
                         [J + "evaluateWithNestedEvent", UE + "evaluate with nested event"],
                         {"prNumber": 42}, {"pull_request": {"number": 42}}))
    cs.append(values("resolve-values", [("context.name", "Alice"), ("context.score", 95)],
                     [J + "resolveReturnsValue", UR + "resolve returns value"], {"name": "Alice", "score": 95}))
    cs.append(values("resolve-nested-values", [("context.loan.amount", 50000), ("context.loan.currency", "USD")],
                     [J + "resolveNestedValue", UR + "resolve nested value"],
                     {"loan": {"amount": 50000, "currency": "USD"}}))
    cs.append(values("resolve-event-values", [("event.orderId", "ord-42"), ("context.prefix", "ORD-"), ("event.id", "42")],
                     [J + "resolveWithEventReturnsValueFromEvent", J + "resolveWithEventCanReferenceBothContextAndEvent"],
                     {"storeId": "s1", "prefix": "ORD-"}, {"orderId": "ord-42", "storeId": "s1", "id": "42"}))
    cs.append(values("resolve-nested-event-field", [("event.payload.customer.email", "a@b.com")],
                     [J + "resolveWithEventSupportsNestedFieldAccess"], {},
                     {"payload": {"customer": {"email": "a@b.com"}}}))
    payload = {"repository": "apitomy/flow",
               "pull_request": {"number": 42, "author": {"login": "alice"}, "merged": True},
               "labels": ["bug", "urgent"]}
    cs.append(conditions("parsed-json-nested-access", [
        ("context.eventPayload.repository == 'apitomy/flow'", True),
        ("context.eventPayload.pull_request.number == 42", True),
        ("context.eventPayload.pull_request.author.login == 'alice'", True),
        ("context.eventPayload.pull_request.merged", True)],
        [J + "jacksonObjectNodeNestedAccess", UE + "nested object access (parsed JSON)"], {"eventPayload": payload}))
    labels = {"eventPayload": {"labels": ["bug", "urgent"]}}
    cs.append(conditions("array-bracket-access", [("context.eventPayload.labels[0] == 'bug'", True),
                                                  ("context.eventPayload.labels[1] == 'urgent'", True)],
                         [J + "jacksonArrayAccessBracketNotation", UE + "array access via bracket notation"], labels))
    cs.append(case("expression.parity.array-dot-index-is-invalid", COMMON,
                   [expr("evaluate", "context.eventPayload.labels.0 == 'bug'", labels)], invalid("evaluate"),
                   description="Dot-number array access is not EL syntax and is rejected at parse time.",
                   provenance=[J + "jacksonArrayAccessDotNotationUnsupported",
                               UE + "array access via dot notation is unsupported (throws)"]))
    cs.append(conditions("numeric-string-equality", [("context.score == '85'", True), ("context.score == '86'", False)],
                         [UC + "numeric coercion in equality (number vs numeric string)"], {"score": 85}))
    cs.append(conditions("comparison-operators", [("context.n >= 10", True), ("context.n <= 9", False),
                                                  ("context.n < 20", True)],
                         [UC + "comparison operators"], {"n": 10}))
    cs.append(conditions("relational-against-null-is-false", [("context.missing > 5", False), ("context.missing < 5", False),
                                                              ("context.missing >= 5", False),
                                                              ("context.missing <= 5", False)],
                         [UC + "relational operators against null are false"], {}))
    cs.append(conditions("keyword-operators", [("context.a and not context.b", True), ("context.a or context.b", True),
                                               ("context.score gt 80", True), ("context.score lt 80", False),
                                               ("context.score eq 85", True), ("context.score ne 85", False)],
                         [UC + "keyword operators (and, or, not, eq, ne, gt, lt)"], {"a": True, "b": False, "score": 85}))
    cs.append(case("expression.parity.empty-operator", COMMON,
                   [expr("missing", "empty context.missing", {}), expr("emptyList", "empty context.list", {"list": []}),
                    expr("list", "empty context.list", {"list": [1]}), expr("emptyStr", "empty context.str", {"str": ""}),
                    expr("str", "empty context.str", {"str": "x"})],
                   flat(condition("missing", True), condition("emptyList", True), condition("list", False),
                        condition("emptyStr", True), condition("str", False)),
                   provenance=[UC + "empty operator"]))
    cs.append(case("expression.parity.arithmetic", COMMON,
                   [expr("add", "context.a + context.b", {"a": 2, "b": 3}), expr("mul", "context.a * 2", {"a": 4}),
                    expr("mod", "10 mod 3"), expr("div", "10 div 4")],
                   flat(value("add", 5), value("mul", 8), value("mod", 1), value("div", 2.5)),
                   provenance=[UC + "arithmetic"]))
    cs.append(conditions("parentheses-and-precedence", [("(context.a + context.b) == context.c", True),
                                                        ("context.a + context.b == context.c", True),
                                                        ("context.a == 1 || context.b == 99 && context.c == 99", True)],
                         [UC + "parentheses and precedence"], {"a": 1, "b": 2, "c": 3}))
    cs.append(conditions("bracket-string-key", [("context.map['a-b'] == 'hit'", True)],
                         [UC + "bracket access with string key"], {"map": {"a-b": "hit"}}))
    cs.append(case("expression.parity.syntax-classification", COMMON,
                   [expr("eq", "context.status == 'active'"), expr("empty", ""), expr("and", "context.a && context.b"),
                    expr("words", "this is not valid !!!"), expr("unterminated", "context.status == 'unterminated"),
                    expr("parenMember", "context.(bad)"), expr("dangling", "context.a &&")],
                   [eq("eq", "/classification", "supported"), eq("empty", "/classification", "supported"),
                    eq("and", "/classification", "supported"), eq("words", "/classification", "invalid"),
                    eq("unterminated", "/classification", "invalid"), eq("parenMember", "/classification", "invalid"),
                    eq("dangling", "/classification", "invalid")],
                   description="Syntax classification of valid, blank and malformed sources (isValidExpression).",
                   provenance=[UV + "accepts valid expressions and blanks", UV + "rejects malformed expressions"]))
    # Full Jakarta EL (expression-jakarta-v1): syntax outside the shared subset, evaluated by the Jakarta engine.
    # The same sources are rejected as unsupported by the subset profiles (expression.dialect.* variants).
    jakarta = [("method-invocation", "'abc'.length()", 3), ("static-invocation", "Math.max(1, 2)", 2),
               ("collection-literal", "[1, 2][0]", 1), ("map-literal", "{'key': 7}['key']", 7),
               ("lambda", "(x -> x + 1)(2)", 3), ("assignment-and-sequence", "x = 1; x + 2", 3),
               ("unicode-member", "context.café", 42), ("empty-engine-list", "empty []", True)]
    for slug, source, expected in jakarta:
        cs.append(case(f"expression.jakarta.{slug}", ["expression-jakarta-v1"],
                       [expr("evaluate", source, {"café": 42})],
                       value("evaluate", expected),
                       description="Full Jakarta EL evaluates syntax the browser/Python subset rejects.",
                       provenance=[f"conformance/tck/v1 case expression.dialect.{slug if slug != 'unicode-member' else 'unicode-latin-member'} (Java variant)"]))
    return cs

