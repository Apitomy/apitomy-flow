"""Hand-authored expression edge cases (task 08). Characterized against the Java and browser adapters.

Common cases hold where all three implementations agree; ``expression-subset-v1`` cases pin browser/Python
coercion semantics that Java (Jakarta EL operators) does not share and are therefore not applicable to the Java profile.
"""
from lib import *

E = "ui/src/simulation/elEvaluator.test.ts#"
J = "engine-java/src/test/java/io/apitomy/flow/engine/ConditionEvaluatorTest.java#ConditionEvaluatorTest."
COMMON = ["expression-common-v1"]
SUBSET_CAP = ["expression-subset-v1"]
SUBSET = ["browser-simulation-v1", "python-runtime-v1"]
JAVA = ["java-runtime-v1"]
NULLS = {"present": None, "items": [1], "review": {}, "name": "Alice"}


def expr(cid, source, context=None):
    c = {"id": cid, "op": "expression", "source": source}
    if context is not None:
        c["context"] = context
    return c


def json_value(cid, value, condition=False):
    return [eq(cid, "/classification", "supported"), eq(cid, "/value", {"kind": "json", "value": value}),
            eq(cid, "/condition", condition), absent(cid, "/error")]


def non_finite(cid, value):
    return [eq(cid, "/classification", "supported"), eq(cid, "/value", {"kind": "nonFinite", "value": value}),
            eq(cid, "/condition", False), absent(cid, "/error")]


def failure(cid):
    return [eq(cid, "/classification", "supported"), has(cid, "/error", {"category": "expression"}),
            absent(cid, "/value"), absent(cid, "/condition")]


def values(caseId, requires, rows, description=None, provenance=None):
    """One command per (source, expected value[, context]) row, all asserting a JSON value."""
    program, assertions = [], []
    for i, row in enumerate(rows):
        source, value = row[0], row[1]
        context = row[2] if len(row) > 2 else None
        program.append(expr(f"e{i}", source, context))
        assertions += json_value(f"e{i}", value, value is True)
    return case(caseId, requires, program, assertions, description=description, provenance=provenance)


def cases():
    return [
        values("expression.common.negative-remainder", COMMON,
               [("-5 % 2", -1), ("-5 mod 2", -1), ("5 % -2", 1), ("10 mod 3", 1)],
               description="Remainder takes the dividend's sign (not Python's floor modulo)."),
        case("expression.common.non-boolean-results-are-not-true-conditions", COMMON,
             [expr("number", "1"), expr("text", "'true'"), expr("name", "context.name", {"name": "Alice"})],
             json_value("number", 1) + json_value("text", "true") + json_value("name", "Alice"),
             provenance=[E + "evaluateCondition — parity with ConditionEvaluatorTest > non-boolean result coerces to false (matches Boolean.TRUE.equals)"]),
        case("expression.common.number-is-not-a-boolean", COMMON,
             [expr("ternary", "1 ? 'y' : 'n'"), expr("equality", "1 == true")],
             failure("ternary") + failure("equality"),
             description="Numbers never coerce to booleans (in Python, bool is an int subclass)."),
        case("expression.common.non-finite-results-are-tagged", COMMON,
             [expr("nan", "0 / 0"), expr("inf", "1 / 0"), expr("negInf", "-1 / 0"), expr("overflow", "1e308 * 10")],
             non_finite("nan", "NaN") + non_finite("inf", "Infinity") + non_finite("negInf", "-Infinity")
             + non_finite("overflow", "Infinity")),
        case("expression.common.division-by-negative-zero", COMMON,
             [expr("literal", "1 / -0"), expr("product", "1 / (0 * -1)")],
             [eq("literal", "/classification", "supported"), eq("product", "/classification", "supported"),
              absent("literal", "/error"), absent("product", "/error")],
             variants=[variant(JAVA, "java-integer-negative-zero",
                               [eq("literal", "/value", {"kind": "nonFinite", "value": "Infinity"}),
                                eq("product", "/value", {"kind": "nonFinite", "value": "Infinity"})]),
                       variant(SUBSET, "java-integer-negative-zero",
                               [eq("literal", "/value", {"kind": "nonFinite", "value": "-Infinity"}),
                                eq("product", "/value", {"kind": "nonFinite", "value": "-Infinity"})])]),
        values("expression.common.utf16-string-ordering", COMMON,
               [("'B' < 'a'", True), ("'\uffff' < '\U0001f600'", False), ("'abc' < 'abd'", True)],
               description="Strings order by UTF-16 code units (U+FFFF sorts after a surrogate pair)."),
        values("expression.common.integer-division-yields-fraction", COMMON,
               [("10 / 4", 2.5), ("7 div 2", 3.5)]),
        values("expression.common.numeric-text", COMMON,
               [(source, value, {"total": "149.95", "whole": "10.00", "padded": " 5 ", "blank": "",
                                 "zero": "-0.00"}) for source, value in
                (("context.total > 100", True), ("100 > context.total", False), ("context.total < 200", True),
                 ("context.whole == 10", True), ("context.whole != 10", False), ("context.whole >= 11", False),
                 ("context.padded == 5", True), ("context.padded + 1", 6), ("context.blank + 1", 1),
                 ("context.blank == 0", True), ("context.zero == 0", True), ("context.zero < 0", False),
                 ("context.zero >= 0", True), ("context.total + 0.05", 150), ("context.whole == '10'", False))],
               description="Text next to a number is read as a number: decimals are accepted, surrounding whitespace is "
                           "ignored and blank text is 0. Two texts are compared as text."),
        values("expression.common.null-base-access", COMMON,
               [(source, None, NULLS) for source in
                ("context.missing.a", "context.missing.a.b", "context.missing[0]", "context.missing['k']",
                 "context.present.a", "context.present[0]", "context.items[9].x", "context.review.missing.a",
                 "null.a", "context.missing[1 == true]")],
               description="Reading a property or index of null (a missing key, a JSON null, an index past the end) "
                           "yields null at any depth; the index expression of a null base is not evaluated.",
               provenance=[E + "evaluateCondition — parity with ConditionEvaluatorTest > reading a property or index of null yields null"]),
        values("expression.common.null-base-access-in-operators", COMMON,
               [(source, value, NULLS) for source, value in
                (("context.missing.a == true", False), ("context.missing.a != true", True),
                 ("context.missing.a == null", True), ("context.missing.a == false", False),
                 ("empty context.missing.a", True), ("!context.missing.a", True),
                 ("context.missing.a ? 'y' : 'n'", "n"), ("context.missing.a || true", True),
                 ("context.missing.a && true", False), ("context.missing.a + 1", 1), ("context.missing.a * 2", 0),
                 ("context.missing.a < 1", False), ("context.missing.a > 1", False),
                 ("context.missing.a <= 1", False), ("context.missing.a >= 1", False))],
               description="A null read through a null base behaves like any other null operand."),
        values("expression.common.object-key-text", COMMON,
               [(source, value, {"approvals": {"42": True, "1.5": "half", "true": "yes"}, "id": 42, "half": 1.5,
                                 "flag": True}) for source, value in
                (("context.approvals[context.id] == true", True), ("context.approvals[42]", True),
                 ("context.approvals[40 + 2]", True), ("context.approvals[84 / 2]", True),
                 ("context.approvals[context.half]", "half"), ("context.approvals[context.flag]", "yes"),
                 ("context.approvals[7]", None))],
               description="A number or boolean used to index an object finds the entry with the same text."),
        values("expression.common.array-length", COMMON,
               [(source, value, {"items": ["a", "b"], "none": [], "nested": {"rows": [[1, 2, 3]]},
                                 "own": {"length": "long"}, "plain": {"a": 1}}) for source, value in
                (("context.items.length", 2), ("context.items.length > 0", True), ("context.none.length == 0", True),
                 ("context.nested.rows[0].length", 3), ("context.items[context.items.length - 1]", "b"),
                 ("context.own.length", "long"), ("context.plain.length", None), ("context.missing.length", None))],
               description="length is the number of elements of an array; on an object it is an ordinary key.",
               provenance=[J + "lengthOfAList"]),
        values("expression.common.null-index", COMMON,
               [(source, value, {"items": [1], "keys": {"null": "n"}, "name": "Alice"}) for source, value in
                (("context.items[null]", None), ("context.items[context.missing.at]", None),
                 ("context.items[context.missing.at] == 1", False), ("context.keys[null]", None),
                 ("context.keys['null']", "n"), ("context.name[null]", None))],
               description="A null index or key reads as null, not as element 0 or the key 'null'."),
        values("expression.common.null-ordering", COMMON,
               [(source, value, NULLS) for source, value in
                (("context.missing.a <= context.review.b", True), ("context.present >= context.missing", True),
                 ("context.missing.a < context.review.b", False), ("context.present > context.missing", False),
                 ("null <= null", True), ("null >= 0", False), ("0 <= null", False))],
               description="Two nulls order as equal; a null and any other value are never ordered."),
        case("expression.common.null-base-access-limits", COMMON,
             [expr("left", "context.missing.a += 'x'", NULLS), expr("right", "'x' += context.missing.a", NULLS),
              expr("scalarProperty", "context.name.a", NULLS), expr("scalarIndex", "context.name[0]", NULLS)],
             failure("left") + failure("right") + failure("scalarProperty") + failure("scalarIndex"),
             description="Concatenating the null still fails, and so does reading a member of a string."),
        values("expression.common.string-escapes", COMMON,
               [(r"'it\'s'", "it's"), (r"'a\\b'", "a\\b"), (r"'a\nb'", "a\nb"), (r"'\$5'", "$5"), ("'${x} #{y}'", "${x} #{y}")],
               description="A backslash escapes the next character; n, t and r are control characters.",
               provenance=[J + "stringsAndNamesNeverReadAsSyntax"]),
        values("expression.common.reserved-word-member-names", COMMON,
               [("context.true", 1, {"true": 1}), ("context.class", "gold", {"class": "gold"}),
                ("context.instanceof", None)],
               description="Member names are plain keys, except the operator words of the subset.",
               provenance=[J + "stringsAndNamesNeverReadAsSyntax"]),
        case("expression.common.unknown-root-fails-at-evaluation", COMMON,
             [expr("name", "customer"), expr("member", "customer.name"), expr("lazy", "true ? 1 : customer")],
             failure("name") + failure("member") + json_value("lazy", 1),
             description="Only context and event are root names; any other name parses and fails when evaluated.",
             provenance=[J + "onlyContextAndEventAreRootNames"]),
        case("expression.common.scalar-members-are-an-error", COMMON,
             [expr("text", "context.name.first", {"name": "Ann"}), expr("index", "context.name[0]", {"name": "Ann"}),
              expr("number", "context.n.value", {"n": 1}), expr("length", "context.name.length", {"name": "Ann"})],
             failure("text") + failure("index") + failure("number") + failure("length"),
             description="Only objects and arrays can be navigated."),
        # ---- browser/Python subset semantics that Java does not share --------------------------------------
        values("expression.subset.numeric-string-forms", SUBSET_CAP,
               [("'0x10' + 0", 16), ("' 12 ' + 0", 12), ("'1e3' + 0", 1000), ("'' + 1", 1)],
               description="Numeric strings follow JavaScript Number(string): hex, surrounding whitespace, "
                           "exponents and blank-as-zero. Java rejects hex and whitespace."),
        case("expression.subset.rejected-numeric-strings", SUBSET_CAP,
             [expr("underscore", "'1_0' + 0"), expr("word", "'inf' + 0")], failure("underscore") + failure("word")),
        values("expression.subset.nan-comparisons", SUBSET_CAP,
               [("(0/0) == (0/0)", False), ("(0/0) < 1", False), ("(0/0) <= 1", True)],
               description="NaN is never equal; the browser comparator orders NaN as equal for <=/>= "
                           "(Java: NaN == NaN is true and NaN <= 1 is false)."),
        case("expression.subset.remainder-by-zero", SUBSET_CAP, [expr("zero", "5 % 0")],
             non_finite("zero", "NaN"), description="Java raises an evaluation error."),
        values("expression.subset.number-text-in-concatenation", SUBSET_CAP,
               [("1e21 += ''", "1e+21"), ("1e-7 += ''", "1e-7"), ("10 / 5 += ''", "2"), ("-0 += ''", "0")],
               description="Numbers concatenate in JavaScript String(number) form (Java: 1.0E21, 2.0)."),
        values("expression.subset.index-coercion", SUBSET_CAP,
               [("context.l[true]", 20, {"l": [10, 20]}), ("context.l['1']", 20, {"l": [10, 20]}),
                ("context.l[1.5]", None, {"l": [10, 20]}),
                ("context.o[1]", "one", {"o": {"1": "one"}})],
               description="Array indexes use Number(index) (non-integers miss); object keys use String(index). "
                           "Java truncates 1.5 and rejects boolean indexes."),
        values("expression.subset.container-string-equality", SUBSET_CAP,
               [("context.l == '1,2'", True, {"l": [1, 2]}), ("context.o == '[object Object]'", True, {"o": {"a": 1}})],
               description="Comparing a container with a string uses JavaScript String(container)."),
    ]
