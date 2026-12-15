"""Inventory native Java and Vitest tests and validate the migration map against them.

Scanning is deliberately lexical: Java methods annotated ``@Test``, ``@ParameterizedTest`` or
``@TestFactory`` under ``engine-java/src/test/java`` and Vitest ``it``/``test`` calls in ``ui/src`` test files.
Generated tests (parameterized rows, dynamic factories, loops, template-literal titles) are recorded as one
family per source declaration. The migration map must give each family an explicit fixture record rather
than claiming every generated row was enumerated.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flow_tck.corpus import Corpus

JAVA_TEST_ROOT: str = "engine-java/src/test/java"
VITEST_ROOT: str = "ui/src"
VITEST_SUFFIXES: tuple[str, ...] = (".test.ts", ".test.tsx")

CATEGORY_TEST: str = "test"
CATEGORY_PARAMETERIZED: str = "parameterized-family"
CATEGORY_DYNAMIC: str = "dynamic-family"

JAVA_PACKAGE: str = "engine-java/src/test/java/io/apitomy/flow/"

#: Source files listed in the migration matrix (docs/superpowers/plans/...-migration.md, sections 3 and 4).
#: Their tests start as ``pending`` until the matrix review assigns ``shared`` or ``native`` per test.
MATRIX_SOURCES: frozenset[str] = frozenset(
    [JAVA_PACKAGE + name for name in (
        "engine/ConformanceTest.java", "engine/ConditionEvaluatorTest.java", "engine/WorkflowEngineStartTest.java",
        "engine/WorkflowEngineCompleteTest.java", "engine/AsyncActionNodeTest.java", "engine/WaitNodeTest.java",
        "engine/WorkflowEngineParallelTest.java", "engine/ParallelRegionsTest.java",
        "engine/ParallelTopologyTest.java", "engine/WorkflowEngineErrorTest.java",
        "engine/WorkflowEngineStructuredErrorTest.java", "engine/WorkflowEngineEligibilityTest.java",
        "engine/WorkflowEngineContextKeyTest.java", "engine/WorkflowEngineHumanTaskOutputTest.java",
        "engine/WorkflowEngineHumanTaskTitleTest.java", "engine/WorkflowEngineHumanTaskBodyTest.java",
        "engine/WorkflowEngineHistoryInputTest.java", "engine/WorkflowEngineEventCorrelationTest.java",
        "engine/WorkflowEngineCorrelationKeyTest.java", "engine/WorkflowEngineReceiveEventOutputMappingsTest.java",
        "engine/ReceiveEventTimeoutTest.java", "engine/LoanApprovalEndToEndTest.java",
        "engine/WorkflowEngineOwnershipTest.java", "engine/GraphReuseTest.java",
        "validation/WorkflowValidatorTest.java", "validation/WorkflowBoundaryTest.java",
        "model/WorkflowSerializationTest.java", "model/WorkflowInstanceModelTest.java", "model/NodeConfigTest.java",
        "model/JsonOwnershipTest.java", "model/ReceiveEventInfoTest.java", "model/EventLookbackTest.java",
        "model/OutputDefinitionTest.java", "changeset/ContentRevisionTest.java",
        "changeset/ChangeSetConformanceTest.java",
    )]
    + ["ui/src/" + name for name in (
        "simulation/conformance.test.ts", "simulation/elEvaluator.test.ts", "simulation/textTemplate.test.ts",
        "simulation/simulate.test.ts", "simulation/parallelRegions.test.ts", "simulation/parallelTopology.test.ts",
        "validation/validateWorkflow.test.ts", "validation/receiveEventTimeout.test.ts",
        "utils/workflowBoundary.test.ts", "utils/workflowIo.test.ts", "utils/workflowIo.layout.test.ts",
        "utils/lookback.test.ts", "utils/correlationKey.test.ts", "utils/nodeInputs.test.ts",
        "utils/humanTaskSummary.test.ts", "changeset/contentRevision.test.ts",
        "changeset/changesets.conformance.test.ts", "changeset/validationDelta.test.ts",
    )]
)

#: UI test files outside the matrix list that exercise genuine shared engine/document behavior (task 01
#: review): shared wire/config fixtures and change-set application semantics. They start as ``pending``.
ADDITIONAL_SHARED_SOURCES: frozenset[str] = frozenset([
    "ui/src/types/schema.contract.test.ts",
    "ui/src/types/workflow.contract.test.ts",
    "ui/src/changeset/applyChangeSet.test.ts",
])

#: Source files the matrix classifies as native in their entirety, with the reason.
NATIVE_SOURCES: dict[str, str] = {
    JAVA_PACKAGE + "engine/ArchitectureBenchmarkTest.java":
        "Native benchmark: timing, warmup and diagnostic measurements are not semantic TCK behavior "
        "(migration matrix section 3).",
}

NATIVE_UI_REASON: str = (
    "Native UI/editor test (hooks, components, editor state, diff, layout, rendering or other browser-only "
    "behavior) outside the migration matrix engine families; retained natively (migration matrix section 4)."
)

def _java_id(path: str, symbol: str) -> str:
    """Return the source ID of a Java test below ``engine-java/src/test/java/io/apitomy/flow/``."""
    return f"{JAVA_PACKAGE}{path}#{symbol}"


def _vitest_id(path: str, symbol: str) -> str:
    """Return the source ID of a Vitest test below ``ui/src/``."""
    return f"ui/src/{path}#{symbol}"


FORK_BUDGET_TITLE: str = "shared advancement budgets > ${fixture.name}: ${stepping ? 'step' : 'run'}"

#: Fixture-driven generated families: sourceId -> (fixture file, selection rule).
FIXTURE_FAMILIES: dict[str, tuple[str, str]] = {
    _java_id("engine/ConformanceTest.java", "ConformanceTest.expressionContract"):
        ("conformance/expressions.json", "all"),
    _java_id("engine/ConformanceTest.java", "ConformanceTest.expressionValidationContract"):
        ("conformance/expressions.json", "nonBlankExpression"),
    _java_id("engine/ConformanceTest.java", "ConformanceTest.routingContract"): ("conformance/routing.json", "all"),
    _java_id("engine/ConformanceTest.java", "ConformanceTest.budgetContract"): ("conformance/budgets.json", "all"),
    _java_id("engine/ConformanceTest.java", "ConformanceTest.forkBudgetContract"):
        ("conformance/fork-budgets.json", "all"),
    _java_id("engine/ConformanceTest.java", "ConformanceTest.durationContract"): ("conformance/validation.json", "all"),
    _java_id("engine/ParallelTopologyTest.java", "ParallelTopologyTest.analyzerAndValidatorAgree"):
        ("conformance/parallel-topology.json", "all"),
    _java_id("engine/ParallelTopologyTest.java",
           "ParallelTopologyTest.rejectsBeforeSideEffectsOrCompletesBalancedRegions"):
        ("conformance/parallel-topology.json", "all"),
    _java_id("engine/ParallelTopologyTest.java", "ParallelTopologyTest.balancedRegionsResumeInEitherOrder"):
        ("conformance/parallel-topology.json", "withoutProblem"),
    _java_id("changeset/ContentRevisionTest.java", "ContentRevisionTest.matchesSharedVector"):
        ("conformance/content-revision.json", "all"),
    _java_id("changeset/ChangeSetConformanceTest.java", "ChangeSetConformanceTest.matchesSharedVector"):
        ("conformance/changesets.json", "all"),
    _vitest_id("simulation/conformance.test.ts", "shared expression conformance > ${fixture.name}: evaluation"):
        ("conformance/expressions.json", "all"),
    _vitest_id("simulation/conformance.test.ts",
             "shared expression conformance > ${fixture.name}: condition and event mapping validation"):
        ("conformance/expressions.json", "nonBlankExpression"),
    _vitest_id("simulation/conformance.test.ts", "shared routing and serialization conformance > <expr:fixture.name>"):
        ("conformance/routing.json", "all"),
    _vitest_id("simulation/conformance.test.ts", FORK_BUDGET_TITLE):
        ("conformance/fork-budgets.json", "all x {step, run}"),
    _vitest_id("simulation/conformance.test.ts", FORK_BUDGET_TITLE + "~2"):
        ("conformance/budgets.json", "all x {step, run}"),
    _vitest_id("simulation/conformance.test.ts", "shared duration validation > <expr:fixture.name>"):
        ("conformance/validation.json", "all"),
    _vitest_id("simulation/parallelTopology.test.ts",
             "shared parallel topology fixtures > ${fixture.name}: analyzer and validator agree"):
        ("conformance/parallel-topology.json", "all"),
    _vitest_id("simulation/parallelTopology.test.ts",
             "shared parallel topology fixtures > ${fixture.name}: rejects before entry or completes balanced regions"):
        ("conformance/parallel-topology.json", "all"),
    _vitest_id("changeset/contentRevision.test.ts", "shared content revision vectors > <expr:vector.name>"):
        ("conformance/content-revision.json", "all"),
    _vitest_id("changeset/changesets.conformance.test.ts", "shared change-set vectors > <expr:fixture.name>"):
        ("conformance/changesets.json", "all"),
    _vitest_id("types/schema.contract.test.ts",
             "version 1 shared wire contract > rejects structurally invalid $type config"):
        ("conformance/config-invalid-v1.json", "all"),
}


@dataclass(frozen=True)
class SourceTest:
    """One inventoried native test method/title, or one generated-test family."""

    sourceId: str
    file: str
    symbol: str
    category: str
    language: str
    parameters: str | None = None


@dataclass(frozen=True)
class InventoryProblem:
    """A discrepancy between the source inventory and the migration map."""

    kind: str
    sourceId: str
    message: str


def inventory_sources(root: Path) -> list[SourceTest]:
    """Return every Java and Vitest test below ``root`` in deterministic file/declaration order."""
    sources: list[SourceTest] = []
    javaRoot = root / JAVA_TEST_ROOT
    if javaRoot.is_dir():
        for path in sorted(javaRoot.rglob("*.java")):
            sources.extend(_scan_java(path.relative_to(root).as_posix(), path.read_text(encoding="utf-8")))
    vitestRoot = root / VITEST_ROOT
    if vitestRoot.is_dir():
        for path in sorted(vitestRoot.rglob("*")):
            if path.is_file() and path.name.endswith(VITEST_SUFFIXES):
                sources.extend(_scan_vitest(path.relative_to(root).as_posix(), path.read_text(encoding="utf-8")))
    return sources


def _with_ids(file: str, entries: list[tuple[str, str, str, str | None]]) -> list[SourceTest]:
    """Assign stable IDs; repeated symbols in one file get ``~n`` suffixes in declaration order."""
    counts: dict[str, int] = {}
    result: list[SourceTest] = []
    for symbol, category, language, parameters in entries:
        counts[symbol] = counts.get(symbol, 0) + 1
        suffix = "" if counts[symbol] == 1 else f"~{counts[symbol]}"
        result.append(SourceTest(f"{file}#{symbol}{suffix}", file, symbol, category, language, parameters))
    return result


JAVA_ANNOTATION = re.compile(r"^\s*@(Test|ParameterizedTest|TestFactory)\b")
JAVA_PARAMETER_SOURCE = re.compile(r"^\s*@(ValueSource|MethodSource|CsvSource|EnumSource|ArgumentsSource)\b.*$")
JAVA_METHOD = re.compile(r"^\s*(?:(?:public|protected|private|static|final)\s+)*[\w<>\[\],.? ]+?\s+(\w+)\s*\(")
JAVA_CLASS = re.compile(r"\b(?:class|record|interface)\s+(\w+)")


def _scan_java(file: str, text: str) -> list[SourceTest]:
    """Scan one Java source for test methods."""
    lines = text.splitlines()
    classMatch = JAVA_CLASS.search(text)
    className = classMatch.group(1) if classMatch else Path(file).stem
    entries: list[tuple[str, str, str, str | None]] = []
    index = 0
    while index < len(lines):
        annotation = JAVA_ANNOTATION.match(lines[index])
        if not annotation:
            index += 1
            continue
        kind = annotation.group(1)
        parameters: list[str] = []
        index += 1
        while index < len(lines) and (lines[index].strip().startswith("@") or not lines[index].strip()):
            annotationText = lines[index].strip()
            index += 1
            while annotationText.count("(") > annotationText.count(")") and index < len(lines):
                annotationText += " " + lines[index].strip()
                index += 1
            if JAVA_PARAMETER_SOURCE.match(annotationText):
                parameters.append(annotationText)
        method = JAVA_METHOD.match(lines[index]) if index < len(lines) else None
        if method is None:
            raise ValueError(f"{file}:{index + 1}: test annotation not followed by a method declaration")
        category = {"Test": CATEGORY_TEST, "ParameterizedTest": CATEGORY_PARAMETERIZED,
                    "TestFactory": CATEGORY_DYNAMIC}[kind]
        entries.append((f"{className}.{method.group(1)}", category, "java",
                        " ".join(parameters) if parameters else None))
    return _with_ids(file, entries)


VITEST_CALL = re.compile(r"(?<![\w.$])(describe|it|test)\b")
VITEST_MODIFIER = re.compile(r"\s*\.\s*(\w+)")
VITEST_CALL_MODIFIERS: frozenset[str] = frozenset({"each", "skipIf", "runIf", "for"})


def _skip_string(text: str, index: int) -> int:
    """Return the index just past the string/template literal starting at ``index``."""
    quote = text[index]
    index += 1
    depth = 0
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if quote == "`" and char == "$" and text.startswith("${", index):
            depth += 1
            index += 2
            continue
        if quote == "`" and depth and char == "}":
            depth -= 1
        elif char == quote and not depth:
            return index + 1
        index += 1
    return index


def _matching_paren(text: str, openIndex: int) -> int:
    """Return the index of the parenthesis closing the one at ``openIndex`` (string/comment aware)."""
    depth = 0
    index = openIndex
    while index < len(text):
        char = text[index]
        if char in "'\"`":
            index = _skip_string(text, index)
            continue
        if text.startswith("//", index):
            newline = text.find("\n", index)
            index = len(text) if newline < 0 else newline
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            index = len(text) if end < 0 else end + 2
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return len(text) - 1


def _first_argument(text: str, start: int) -> tuple[str, bool]:
    """Return the title expression starting at ``start`` and whether it is a static string literal."""
    while text[start].isspace():
        start += 1
    if text[start] in "'\"`":
        end = _skip_string(text, start)
        raw = text[start + 1:end - 1]
        isStatic = not (text[start] == "`" and "${" in raw)
        return (raw if not isStatic else _unescape(raw)), isStatic
    end = start
    while end < len(text) and text[end] not in ",)":
        end += 1
    return "<expr:" + text[start:end].strip() + ">", False


ESCAPES: dict[str, str] = {"n": "\n", "t": "\t", "r": "\r", "0": "\0"}


def _unescape(raw: str) -> str:
    """Decode the simple JavaScript escape sequences that appear in literal test titles."""
    result: list[str] = []
    index = 0
    while index < len(raw):
        if raw[index] == "\\" and index + 1 < len(raw):
            result.append(ESCAPES.get(raw[index + 1], raw[index + 1]))
            index += 2
        else:
            result.append(raw[index])
            index += 1
    return "".join(result)


def _scan_vitest(file: str, text: str) -> list[SourceTest]:
    """Scan one Vitest source for ``it``/``test`` titles nested in ``describe`` blocks."""
    describes: list[tuple[int, int, str]] = []
    tests: list[tuple[int, str, str, str | None]] = []
    for name, openIndex, parameters in _iter_calls(text):
        title, isStatic = _first_argument(text, openIndex + 1)
        if name == "describe":
            describes.append((openIndex, _matching_paren(text, openIndex), title))
            continue
        if parameters is not None:
            parameters = _resolve_identifier(text, parameters)
            category = CATEGORY_PARAMETERIZED
        elif isStatic and not _inside_loop(text, describes, openIndex):
            category = CATEGORY_TEST
        else:
            category = CATEGORY_DYNAMIC
        tests.append((openIndex, title, category, parameters))
    entries: list[tuple[str, str, str, str | None]] = []
    for offset, title, category, parameters in tests:
        path = [d[2] for d in describes if d[0] < offset <= d[1]]
        entries.append((" > ".join(path + [title]), category, "vitest", parameters))
    return _with_ids(file, entries)


def _resolve_identifier(text: str, parameters: str) -> str:
    """Replace a bare identifier passed to ``each`` with its ``const`` array initializer from the same file."""
    if not re.fullmatch(r"[A-Za-z_$][\w$]*", parameters):
        return parameters
    declaration = re.search(r"\bconst\s+" + re.escape(parameters) + r"\b[^\n]*?=\s*\[", text)
    if declaration is None:
        return parameters
    openIndex = declaration.end() - 1
    return f"{parameters} = " + text[openIndex:_matching_paren(text, openIndex) + 1]


def _parse_call(text: str, index: int) -> tuple[int, str | None] | None:
    """Parse ``.modifier`` chains after describe/it/test; return the title call's open paren and each() rows."""
    parameters: str | None = None
    while True:
        modifier = VITEST_MODIFIER.match(text, index)
        if modifier is None:
            break
        index = modifier.end()
        if modifier.group(1) in VITEST_CALL_MODIFIERS:
            while index < len(text) and text[index].isspace():
                index += 1
            if index >= len(text) or text[index] != "(":
                return None
            closeIndex = _matching_paren(text, index)
            if modifier.group(1) in ("each", "for"):
                parameters = text[index + 1:closeIndex].strip()
            index = closeIndex + 1
    while index < len(text) and text[index].isspace():
        index += 1
    if index >= len(text) or text[index] != "(":
        return None
    return index, parameters


def _iter_calls(text: str) -> Iterator[tuple[str, int, str | None]]:
    """Yield (name, title-call open paren, each() rows) for describe/it/test calls outside strings/comments."""
    index = 0
    while index < len(text):
        char = text[index]
        if char in "'\"`":
            index = _skip_string(text, index)
            continue
        if text.startswith("//", index):
            newline = text.find("\n", index)
            index = len(text) if newline < 0 else newline
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            index = len(text) if end < 0 else end + 2
            continue
        match = VITEST_CALL.match(text, index)
        if match:
            call = _parse_call(text, match.end())
            if call is not None:
                yield match.group(1), call[0], call[1]
                index = call[0] + 1
                continue
            index = match.end()
            continue
        if char.isalnum() or char in "_$":
            while index < len(text) and (text[index].isalnum() or text[index] in "_$"):
                index += 1
            continue
        index += 1


LOOP = re.compile(r"\b(for|while)\s*\(|\.(forEach|map)\s*\(")


def _inside_loop(text: str, describes: list[tuple[int, int, str]], offset: int) -> bool:
    """Return whether a static title sits inside a loop within its innermost describe (a generated family)."""
    enclosing = [d for d in describes if d[0] < offset <= d[1]]
    start = enclosing[-1][0] if enclosing else 0
    for loop in LOOP.finditer(text, start, offset):
        bodyOpen = text.find("{", loop.end())
        if 0 <= bodyOpen < offset and _matching_paren(text, bodyOpen) > offset:
            return True
    return False


def _fixture_ids(root: Path, fixtureSource: str, selection: str) -> list[str]:
    """Return the fixture names a generated family expands over, honoring its selection rule."""
    names: list[str] = []
    for relativePath in fixtureSource.split("+"):
        data: Any = json.loads((root / relativePath).read_text(encoding="utf-8"))
        rows = data["cases"] if isinstance(data, dict) else data
        for row in rows:
            if selection == "nonBlankExpression" and not str(row.get("expression", "")).strip():
                continue
            if selection == "withoutProblem" and "problem" in row:
                continue
            names.append(row["name"] if "name" in row else f"{row['type']}:{row['code']}")
    return names


def _split_top_level(text: str) -> list[str]:
    """Split a bracketed list body on top-level commas (string, bracket and brace aware)."""
    parts: list[str] = []
    depth = 0
    start = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char in "'\"`":
            index = _skip_string(text, index)
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:index])
            start = index + 1
        index += 1
    parts.append(text[start:])
    return [part.strip() for part in parts if part.strip()]


ROW_LABEL = re.compile(r"""\b(?:label|type|state|name)\s*:\s*(?:'([^']*)'|"([^"]*)")""")


def _element_id(element: str) -> str:
    """Return a readable row ID for one inline parameter element."""
    if element[0] in "'\"" and _skip_string(element, 0) == len(element):
        return _unescape(element[1:-1])
    if element.startswith("[") and element.endswith("]"):
        inner = _split_top_level(element[1:-1])
        return _element_id(inner[0]) if inner else "[]"
    if element.startswith("{"):
        label = ROW_LABEL.search(element)
        if label:
            return label.group(1) if label.group(1) is not None else label.group(2)
    return " ".join(element.split())


def _list_body(text: str) -> str | None:
    """Return the body of the leading ``[...]`` or ``{...}`` list in ``text``, if any."""
    text = text.strip()
    if not text or text[0] not in "[{":
        return None
    return text[1:_matching_paren(text, 0)]


def family_row_ids(parameters: str | None) -> list[str]:
    """Return row IDs for an inline parameter source.

    Supports ``@ValueSource`` (strings/booleans/ints/longs/doubles), ``@EnumSource(names = ...)``,
    ``@CsvSource`` rows and Vitest ``each`` arrays (primitives, tuples keyed by their first element, objects
    keyed by ``label``/``type``/``state``/``name``). Returns an empty list for anything else.
    """
    if not parameters:
        return []
    text = parameters.strip()
    annotation = re.match(r"@(\w+)\((.*)\)\s*$", text, re.DOTALL)
    if annotation:
        kind, arguments = annotation.groups()
        if kind == "ValueSource":
            valueMatch = re.match(r"\s*(?:strings|booleans|ints|longs|doubles)\s*=\s*(.*)$", arguments, re.DOTALL)
            text = valueMatch.group(1) if valueMatch else ""
        elif kind == "EnumSource":
            names = re.search(r"\bnames\s*=\s*(\{.*?\}|\"[^\"]*\")", arguments, re.DOTALL)
            text = names.group(1) if names else ""
        elif kind == "CsvSource":
            text = arguments
        else:
            return []
        if text.strip().startswith('"'):
            text = "{" + text + "}"
    text = re.sub(r"^[A-Za-z_$][\w$]*\s*=\s*", "", text.strip())
    text = re.sub(r"\]\s*(?:as\s+const|satisfies\s+[\w<>\[\]]+)\s*$", "]", text.strip())
    body = _list_body(text)
    if body is None:
        return []
    return [_element_id(element) for element in _split_top_level(body)]


#: Hand-authored row IDs for families whose rows are computed in code (method sources, dynamic factories).
HAND_FIXTURE_IDS: dict[str, list[str]] = {
    _java_id("engine/WorkflowEngineParallelTest.java",
             "WorkflowEngineParallelTest.recoveryQueuesPreserveParkedBranches"): [
        f"{path}, blocking={blocking}, sibling={sibling}"
        for path in ("transition", "retry-transition", "edge-error", "no-matching-edge")
        for blocking in ("false", "true")
        for sibling in ("HUMAN_TASK", "RECEIVE_EVENT", "WAIT", "ACTION")
    ],
    _java_id("validation/WorkflowBoundaryTest.java",
             "WorkflowBoundaryTest.rejectsNonStringDeclarationMappingAndOptionKeysBeforeAdaptation"): [
        f"{nodeType} {kind} key={key}"
        for nodeType in ("START", "ACTION", "HUMAN_TASK", "RECEIVE_EVENT")
        for kind in (("declaration",) if nodeType == "RECEIVE_EVENT" else ("declaration", "option"))
        for key in ("42", "null")
    ],
    _java_id("validation/WorkflowBoundaryTest.java",
             "WorkflowBoundaryTest.rejectsMalformedNestedCollectionsAndPrimitives"): [
        "ACTION inputs list: INVALID_INPUTS_TYPE", "ACTION outputs map: INVALID_OUTPUTS_TYPE",
        "ACTION null output: INVALID_OUTPUT_DEFINITION", "ACTION numeric output name: INVALID_OUTPUT_DEFINITION",
        "START inputs map: INVALID_INPUTS_TYPE", "START null input: INVALID_INPUT_DEFINITION",
        "START string required: INVALID_INPUT_DEFINITION", "HUMAN_TASK object description: INVALID_TASK_DESCRIPTION",
        "HUMAN_TASK numeric title: INVALID_TASK_TITLE", "HUMAN_TASK numeric body: INVALID_TASK_BODY",
        "HUMAN_TASK options map: INVALID_OUTPUT_DEFINITION", "HUMAN_TASK null option: MALFORMED_OUTPUT_OPTION",
        "RECEIVE_EVENT match map: INVALID_MATCH_TYPE", "RECEIVE_EVENT null match entry: INVALID_MATCH_TYPE",
        "WAIT numeric duration: INVALID_WAIT_DURATION",
    ],
}


def draft_migration_records(sources: list[SourceTest], root: Path | None = None) -> list[dict[str, Any]]:
    """Return initial migration-map records: ``native`` with reason where the matrix says so, else ``pending``.

    When ``root`` is given, fixture-driven families receive the fixture IDs they expand over.
    """
    records: list[dict[str, Any]] = []
    for source in sources:
        record: dict[str, Any] = {
            "sourceId": source.sourceId, "sourceFile": source.file, "sourceSymbol": source.symbol,
            "category": source.category, "behaviorIds": [], "caseIds": [],
        }
        if source.file in NATIVE_SOURCES:
            record.update(disposition="native", reason=NATIVE_SOURCES[source.file])
        elif (source.file in MATRIX_SOURCES or source.file in ADDITIONAL_SHARED_SOURCES
              or source.language == "java"):
            record["disposition"] = "pending"
        else:
            record.update(disposition="native", reason=NATIVE_UI_REASON)
        if source.category != CATEGORY_TEST:
            fixture = FIXTURE_FAMILIES.get(source.sourceId)
            if fixture is not None:
                family: dict[str, Any] = {"fixtureSource": fixture[0], "selection": fixture[1], "fixtureIds": []}
                if root is not None:
                    family["fixtureIds"] = _fixture_ids(root, fixture[0], fixture[1].split(" ")[0])
            else:
                family = {"fixtureSource": "inline", "selection": source.parameters or "generated in test source",
                          "fixtureIds": HAND_FIXTURE_IDS.get(source.sourceId)
                          or family_row_ids(source.parameters)}
            record["family"] = family
        records.append(record)
    return records


def validate_inventory(corpus: Corpus, sources: list[SourceTest]) -> list[InventoryProblem]:
    """Compare the corpus migration map with the source inventory.

    Problem kinds: ``unmapped`` (source without record), ``deleted`` (record without source),
    ``duplicate-record``, ``pending`` (allowed during migration, forbidden at final acceptance),
    ``missing-reason`` (native without reason), ``shared-without-cases``, ``unknown-case`` and
    ``missing-family`` (generated family without a fixture record) and ``family-without-fixtures``
    (family record with no fixture IDs).
    """
    problems: list[InventoryProblem] = []
    records: list[dict[str, Any]] = corpus.migration_map.get("records", [])
    caseIds = corpus.case_ids()
    sourceIds = {source.sourceId: source for source in sources}
    seen: set[str] = set()
    for record in records:
        sourceId: str = record["sourceId"]
        if sourceId in seen:
            problems.append(InventoryProblem("duplicate-record", sourceId, "source has more than one record"))
        seen.add(sourceId)
        source = sourceIds.get(sourceId)
        if source is None:
            problems.append(InventoryProblem("deleted", sourceId, "record has no matching source test"))
        elif source.category != CATEGORY_TEST and "family" not in record:
            problems.append(InventoryProblem("missing-family", sourceId,
                                             "generated family needs a fixture record"))
        if "family" in record and not record["family"]["fixtureIds"]:
            problems.append(InventoryProblem("family-without-fixtures", sourceId,
                                             "generated family must list its fixture IDs"))
        disposition = record["disposition"]
        if disposition == "pending":
            problems.append(InventoryProblem("pending", sourceId, "disposition is still pending"))
        elif disposition == "native" and not record.get("reason", "").strip():
            problems.append(InventoryProblem("missing-reason", sourceId, "native disposition needs a reason"))
        elif disposition == "shared" and not record["caseIds"]:
            problems.append(InventoryProblem("shared-without-cases", sourceId, "shared disposition needs case IDs"))
        for caseId in record["caseIds"]:
            if caseId not in caseIds:
                problems.append(InventoryProblem("unknown-case", sourceId, f"unknown case '{caseId}'"))
    for sourceId in sourceIds:
        if sourceId not in seen:
            problems.append(InventoryProblem("unmapped", sourceId, "source test has no migration record"))
    return problems
