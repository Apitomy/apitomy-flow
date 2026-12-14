"""Hand-authored text template cases (task 08). Characterized against the Java and browser adapters."""
from lib import *

T = "ui/src/simulation/textTemplate.test.ts#"
SPLIT = T + "parseTextTemplate > splits literal text and expressions, honoring quotes, nested braces and \\${ escapes"
MALFORMED = T + "parseTextTemplate > throws on unterminated or empty expressions"
PLAIN = T + "classifyTextTemplate > accepts plain text and valid expressions"
INVALID = T + "classifyTextTemplate > rejects unterminated templates and invalid expressions"
ENGINE_ONLY = T + "classifyTextTemplate > reports engine-only syntax as unsupported"
RENDER = T + "renderTextTemplate > renders null results as empty strings and converts other values to text"
TV = ["template-v1"]
SUBSET = ["browser-simulation-v1", "python-runtime-v1"]
JAVA = ["java-runtime-v1"]


def cmd(source, context=None, cid="render"):
    c = {"id": cid, "op": "template", "source": source}
    if context is not None:
        c["context"] = context
    return c


def seg(*parts):
    """Segments from (kind, text) pairs; kind 'e' is an expression, 'l' a literal."""
    return [{"kind": "expression" if k == "e" else "literal", "text": t} for k, t in parts]


def rendered(source, context, segments, text, caseId, provenance=None, description=None):
    return case(caseId, TV, [cmd(source, context)],
                [eq("render", "/classification", "supported"), eq("render", "/segments", segments),
                 eq("render", "/text", text), absent("render", "/error")],
                description=description, provenance=provenance)


def malformed(caseId, source, provenance):
    return case(caseId, TV, [cmd(source)],
                [eq("render", "/classification", "invalid"), absent("render", "/segments"),
                 eq("render", "/text", None), has("render", "/error", {"category": "template-syntax"})],
                provenance=provenance)


def cases():
    return [
        rendered("A ${context.x} B ${'}'} \\${lit} {x}", {"x": "X"},
                 seg(("l", "A "), ("e", "context.x"), ("l", " B "), ("e", "'}'"), ("l", " ${lit} {x}")),
                 "A X B } ${lit} {x}", "template.parse.quotes-escapes-and-literal-braces", [SPLIT]),
        rendered("${ '{' += '}' }!", {}, seg(("e", "'{' += '}'"), ("l", "!")), "{}!",
                 "template.parse.quoted-braces-inside-expression",
                 description="Braces inside a quoted string do not close the expression; the expression is trimmed."),
        rendered("# Title\n\n${context.a} and {braces} $ end", {"a": "A"},
                 seg(("l", "# Title\n\n"), ("e", "context.a"), ("l", " and {braces} $ end")),
                 "# Title\n\nA and {braces} $ end", "template.parse.plain-text-and-lone-delimiters", [PLAIN]),
        rendered("", {}, [], "", "template.parse.empty-source"),
        malformed("template.parse.unterminated-expression", "Hi ${context.x", [MALFORMED, INVALID]),
        malformed("template.parse.empty-expression", "Hi ${ }", [MALFORMED]),
        malformed("template.parse.unterminated-quote-in-expression", "${'}", None),
        case("template.classify.invalid-expression", TV, [cmd("Hi ${'a' +=}")],
             [eq("render", "/classification", "invalid"), eq("render", "/segments", seg(("l", "Hi "), ("e", "'a' +=")))],
             provenance=[INVALID],
             description="Segments parse but the embedded expression is malformed. Rendering policy for the "
                         "failing expression is call-site specific and is not asserted here."),
        rendered("${context.n}|${context.missing}|${context.t}|${context.f}|${context.d}|${context.s}",
                 {"n": 42, "t": True, "f": False, "d": 2.5, "s": "x"},
                 seg(("e", "context.n"), ("l", "|"), ("e", "context.missing"), ("l", "|"), ("e", "context.t"),
                     ("l", "|"), ("e", "context.f"), ("l", "|"), ("e", "context.d"), ("l", "|"), ("e", "context.s")),
                 "42||true|false|2.5|x", "template.render.scalars-null-and-booleans", [RENDER]),
        case("template.render.containers", TV,
             [cmd("${context.o} ${context.l}", {"o": {"a": 1, "b": "x"}, "l": [1, "two", None]})],
             [eq("render", "/classification", "supported"),
              eq("render", "/segments", seg(("e", "context.o"), ("l", " "), ("e", "context.l"))),
              absent("render", "/error")],
             variants=[variant(JAVA, "java-container-text-rendering",
                               [eq("render", "/text", "{a=1, b=x} [1, two, null]")]),
                       variant(SUBSET, "java-container-text-rendering",
                               [eq("render", "/text", '{"a":1,"b":"x"} [1,"two",null]')])]),
        case("template.classify.engine-only-syntax", TV,
             [cmd("Hi ${context.items.stream().count()}", {"items": []})],
             [eq("render", "/segments", seg(("l", "Hi "), ("e", "context.items.stream().count()")))],
             provenance=[ENGINE_ONLY],
             variants=[variant(JAVA, "subset-unsupported-expression",
                               [eq("render", "/classification", "supported"), eq("render", "/text", "Hi 0")]),
                       variant(SUBSET, "subset-unsupported-expression",
                               [eq("render", "/classification", "unsupported"), eq("render", "/text", None),
                                has("render", "/error", {"category": "expression"})])]),
    ]
