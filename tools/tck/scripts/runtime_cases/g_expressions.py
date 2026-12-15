"""Hand-authored expression edge cases (task 08). Characterized against the Java and browser adapters.

Common cases hold where all three implementations agree; ``expression-subset-v1`` cases pin browser/Python
semantics that Java (full Jakarta EL) does not share and are therefore not applicable to the Java profile.
"""
from lib import *

E = "ui/src/simulation/elEvaluator.test.ts#"
COMMON = ["expression-common-v1"]
SUBSET_CAP = ["expression-subset-v1"]
SUBSET = ["browser-simulation-v1", "python-runtime-v1"]
JAVA = ["java-runtime-v1"]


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
                ("context.l[1.5]", None, {"l": [10, 20]}), ("context.l.length", 2, {"l": [10, 20]}),
                ("context.o[1]", "one", {"o": {"1": "one"}})],
               description="Array indexes use Number(index) (non-integers miss); object keys use String(index); "
                           "arrays expose length. Java truncates 1.5, rejects boolean indexes and length, and "
                           "does not convert numeric object keys."),
        values("expression.subset.container-string-equality", SUBSET_CAP,
               [("context.l == '1,2'", True, {"l": [1, 2]}), ("context.o == '[object Object]'", True, {"o": {"a": 1}})],
               description="Comparing a container with a string uses JavaScript String(container)."),
    ]
