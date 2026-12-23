from lib import *

T = "WorkflowEngineHumanTaskTitleTest"
B = "WorkflowEngineHumanTaskBodyTest"
A = "WorkflowEngineHumanTaskAssigneesTest"
E = "engine-java/src/main/java/io/apitomy/flow/engine/WorkflowEngine.java"
SIM = "ui/src/simulation/simulate.test.ts#recorded assignees > "
HI = "WorkflowEngineHistoryInputTest"
RP = ["routing-pending-v1"]
H = ["runtime-host-v1"]


def task_wf(**config):
    task = {"id": "task", "name": "Review Task", "type": "human-task", "config": config, "position": POS}
    return wf([start(), task, end()], [edge("e1", "start", "task"), edge("e2", "task", "end")], "wf")


TITLES = [  # slug, title config (None = absent), context, expected, provenance method
    ("expression", "'Review ' += context.cveId", {"cveId": "CVE-2024-1234"}, "Review CVE-2024-1234",
     "resolvesTitleExpressionAgainstContext"),
    ("number-result", "context.count", {"count": 42}, "42", "convertsNonStringResultsToText"),
    ("absent", None, {}, "Review Task", "fallsBackToNodeNameWhenAbsentOrBlank"),
    ("blank", "  ", {}, "Review Task", "fallsBackToNodeNameWhenAbsentOrBlank"),
    ("null-operand-failure", "'Review ' += context.missing", {}, "Review Task", "fallsBackToNodeNameWhenExpressionFailsOrIsNull"),
    ("null-result", "context.missing", {}, "Review Task", "fallsBackToNodeNameWhenExpressionFailsOrIsNull"),
    ("unparseable", "'unterminated", {}, "Review Task", "fallsBackToNodeNameWhenExpressionFailsOrIsNull"),
]

BODIES = [  # slug, description, body, context, expected body, provenance method
    ("markdown-interpolation", "Do it", "## Review ${context.cveId}\n\nSeverity: **${context.severity}**",
     {"cveId": "CVE-1", "severity": "high"}, "## Review CVE-1\n\nSeverity: **high**", "interpolatesEmbeddedExpressionsIntoMarkdown"),
    ("literal", None, "# Plain *markdown*", {}, "# Plain *markdown*", "returnsLiteralBodyUnchanged"),
    ("number-result", None, "Count: ${context.count}", {"count": 42}, "Count: 42", "convertsNonStringResultsToText"),
    ("braces-and-quotes", None, "${'a}b'} ${context.v}", {"v": "x"}, "a}b x", "handlesBracesAndQuotesInsideExpressions"),
    ("null-result-is-empty", "Do it", "A: ${context.missing}, B: ${context.v}", {"v": "ok"}, "A: , B: ok",
     "replacesFailingOrNullExpressionsWithEmptyString"),
    ("failure-is-empty", "Do it", "X ${'a' += context.missing} Y", {}, "X  Y", "replacesFailingOrNullExpressionsWithEmptyString"),
    ("absent-falls-back-to-description", "Do it", None, {}, "Do it", "fallsBackToDescriptionWhenAbsentOrBlank"),
    ("blank-falls-back-to-description", "Do it", "   ", {}, "Do it", "fallsBackToDescriptionWhenAbsentOrBlank"),
    ("absent-without-description", None, None, {}, None, "fallsBackToDescriptionWhenAbsentOrBlank"),
    ("unparseable-falls-back-to-description", "Do it", "Hello ${context.name", {"name": "x"}, "Do it",
     "fallsBackToDescriptionWhenTemplateCannotBeParsed"),
]

ASSIGNEES = [  # slug, assignees, context, expected, provenance
    ("literal", ["'alice'", "'o\\'brien'"], {}, ["alice", "o'brien"], [src(A, "resolvesLiteralsAndExpressionsInOrder")]),
    ("expression", ["context.event.owner", "'team-' += context.team", "context.id"],
     {"event": {"owner": "bob"}, "team": "red", "id": 42}, ["bob", "team-red", "42"],
     [src(A, "resolvesLiteralsAndExpressionsInOrder")]),
    ("failing-and-null-entries-are-dropped", ["context.missing", "'unterminated", "alice", " ", "'bob'"], {}, ["bob"],
     [src(A, "dropsFailingNullAndBlankEntries"), SIM + "resolves entries in order and drops the unusable ones"]),
    ("container-results-are-dropped", ["context.list", "context.map", "'bob'"], {"list": ["a"], "map": {"a": 1}}, ["bob"],
     [src(A, "dropsObjectAndListResults"), SIM + "resolves entries in order and drops the unusable ones"]),
    ("scalar-results-become-text", ["context.flag", "!context.flag", "context.ratio", "context.minus"],
     {"flag": True, "ratio": 2.5, "minus": -3}, ["true", "false", "2.5", "-3"],
     [E + " (taskAssignees: other values are converted to text)"]),
    ("all-entries-dropped", ["context.missing"], {}, [], [src(A, "dropsFailingNullAndBlankEntries")]),
    ("absent", None, {}, None, [src(A, "absentOrEmptyAssigneesAreEmptyAndNotRecorded"),
                                SIM + "records nothing when no assignees are configured"]),
    ("empty", [], {}, None, [src(A, "absentOrEmptyAssigneesAreEmptyAndNotRecorded"),
                             SIM + "records nothing when no assignees are configured"]),
]


def cases():
    cs = []
    for slug, assignees, context, expected, provenance in ASSIGNEES:
        config = {"description": "d"} if assignees is None else {"description": "d", "assignees": assignees}
        program = [cmd_start(task_wf(**config), context)]
        cs.append(case(
            f"history.assignees.{slug}",
            RP, program,
            [status("start", "waiting"), eq("start", "/state/history/1/assignees", expected) if expected is not None
             else absent("start", "/state/history/1/assignees")],
            description="Assignee expressions resolve at entry in authored order; entries without a scalar value are dropped, and nothing is recorded without configured assignees.",
            provenance=provenance))
        cs.append(case(
            f"history.assignees.{slug}.info",
            H, program + [cmd_info("info", "human-task")], [eq("info", "/info/assignees", expected or [])],
            provenance=[p for p in provenance if not p.startswith(SIM)]))
    cs.append(case(
        "history.assignees.float-valued-text",
        RP, [cmd_start(task_wf(description="d", assignees=["context.n", "context.big"]), {"n": 7.0, "big": 1e20})],
        [status("start", "waiting")],
        description="Float-valued assignees use each runtime's scalar text, like titles: 7.0 and 1.0E20 in Java, "
                    "7 and 100000000000000000000 in Python and the browser.",
        variants=[variant(["java-runtime-v1"], "java-float-scalar-text",
                          [eq("start", "/state/history/1/assignees", ["7.0", "1.0E20"])]),
                  variant(["python-runtime-v1", "browser-simulation-v1"], "java-float-scalar-text",
                          [eq("start", "/state/history/1/assignees", ["7", "100000000000000000000"])])],
        provenance=[E + " (taskAssignees String.valueOf)"]))
    assigned = task_wf(description="d", assignees=["context.owner"])
    cs.append(case(
        "history.assignees.preserved-through-wire-round-trip",
        RP, [cmd_start(assigned, {"owner": "alice"}), {"id": "persist", "op": "roundTrip"},
             cmd_complete("done", None, output={"owner": "bob"})],
        [eq("persist", "/state/history/1/assignees", ["alice"]), eq("done", "/state/history/1/assignees", ["alice"]),
         absent("done", "/state/history/0/assignees"), absent("done", "/state/history/2/assignees"),
         eq("done", "/state/context", {"owner": "bob"})],
        description="Assignees recorded at entry survive the wire and are not rewritten by later context changes.",
        provenance=[src(A, "recordsAssigneesAtEntryAndPreservesThemOnCompletion")]))
    pair = wf([start(), {"id": "task", "name": "Task", "type": "human-task",
                         "config": {"assignees": ["context.owner"]}, "position": POS},
               {"id": "other", "name": "Other", "type": "human-task", "config": {}, "position": POS}, end()],
              [edge("e1", "start", "task"), edge("e2", "start", "other"), edge("e3", "task", "end"),
               edge("e4", "other", "end")], "wf")
    cs.append(case(
        "history.assignees.info-reflects-current-context",
        H + ["parallel-v1"],
        [cmd_start(pair, {"owner": "alice"}), cmd_complete("drift", "other", output={"owner": "bob"}),
         cmd_info("info", "human-task", "task")],
        [eq("drift", "/state/history/1/assignees", ["alice"]), eq("info", "/info/assignees", ["bob"])],
        description="Info re-resolves assignees against the current context while the visit keeps its entry-time value."))
    for slug, title, context, expected, method in TITLES:
        config = {"description": "Do it"}
        if title is not None:
            config["title"] = title
        program = [cmd_start(task_wf(**config), context)]
        cs.append(case(
            f"history.title.{slug}",
            RP, program, [status("start", "waiting"), eq("start", "/state/history/1/title", expected)],
            description="The human-task title is resolved at entry and recorded on the visit; absent, blank, failing or null titles fall back to the node name.",
            provenance=[src(T, method)]))
        cs.append(case(
            f"history.title.{slug}.info",
            H, program + [cmd_info("info", "human-task")],
            [eq("info", "/info/title", expected), eq("info", "/info/nodeName", "Review Task")],
            provenance=[src(T, method)]))
    for slug, description, body, context, expected, method in BODIES:
        config = {}
        if description is not None:
            config["description"] = description
        if body is not None:
            config["body"] = body
        program = [cmd_start(task_wf(**config), context)]
        recorded = expected if body is not None and body.strip() else None
        cs.append(case(
            f"history.body.{slug}",
            RP, program,
            [status("start", "waiting"),
             eq("start", "/state/history/1/body", recorded) if recorded is not None else absent("start", "/state/history/1/body")],
            description="A configured body is rendered at entry and recorded on the visit; without a configured body nothing is recorded.",
            provenance=[src(B, method)]))
        cs.append(case(
            f"history.body.{slug}.info",
            H, program + [cmd_info("info", "human-task")],
            [eq("info", "/info/body", expected), eq("info", "/info/description", description)],
            provenance=[src(B, method)]))
    cs.append(case(
        "history.unsupported-expression-syntax-uses-the-display-fallbacks",
        RP, [cmd_start(task_wf(description="d", title="context.name.toUpperCase()",
                               body="A ${context.name} B ${context.name.toUpperCase()}",
                               assignees=["context.name", "context.name.toUpperCase()"]), {"name": "ann"})],
        [status("start", "waiting"), eq("start", "/state/history/1/title", "Review Task"),
         eq("start", "/state/history/1/body", "A ann B "), eq("start", "/state/history/1/assignees", ["ann"])],
        description="Title, body and assignee expressions outside the expression subset fail like any other: node "
                    "name, empty text and dropped entry."))
    scalars = {"flag": True, "dec": 1.5, "big": 10000000, "v": "x"}
    body = "E \\${literal} ${context.v} | B ${context.flag} | D ${context.dec} | N ${context.big}"
    cs.append(case(
        "history.body.escaped-delimiter-and-scalar-rendering",
        RP, [cmd_start(task_wf(description="d", body=body, title="context.flag"), scalars)],
        [eq("start", "/state/history/1/body", "E ${literal} x | B true | D 1.5 | N 10000000"),
         eq("start", "/state/history/1/title", "true")],
        description="A backslash escapes the template delimiter; booleans and numbers render as their JSON text."))
    containers = {"obj": {"a": 1, "b": "x"}, "arr": [1, "two", None], "nested": {"k": {"z": [1]}}}
    program = [cmd_start(task_wf(description="d", body="O ${context.obj} | A ${context.arr} | M ${context.nested}",
                                 title="context.arr"), containers)]
    java = [eq("start", "/state/history/1/body", "O {a=1, b=x} | A [1, two, null] | M {k={z=[1]}}"),
            eq("start", "/state/history/1/title", "[1, two, null]")]
    compact = [eq("start", "/state/history/1/body", 'O {"a":1,"b":"x"} | A [1,"two",null] | M {"k":{"z":[1]}}'),
               eq("start", "/state/history/1/title", '[1,"two",null]')]
    cs.append(case(
        "history.body.container-rendering",
        RP, program, [status("start", "waiting")],
        description="Objects and arrays embedded in a title/body render with Java String.valueOf text in Java and compact JSON in the browser and Python.",
        variants=[variant(["java-runtime-v1"], "java-container-text-rendering", java),
                  variant(["browser-simulation-v1", "python-runtime-v1"], "java-container-text-rendering", compact)]))
    cs.append(case(
        "history.body.container-rendering.info",
        H, program + [cmd_info("info", "human-task")], [eq("info", "/info/nodeId", "task")],
        variants=[variant(["java-runtime-v1"], "java-container-text-rendering",
                          [eq("info", "/info/body", "O {a=1, b=x} | A [1, two, null] | M {k={z=[1]}}"),
                           eq("info", "/info/title", "[1, two, null]")]),
                  variant(["python-runtime-v1"], "java-container-text-rendering",
                          [eq("info", "/info/body", 'O {"a":1,"b":"x"} | A [1,"two",null] | M {"k":{"z":[1]}}'),
                           eq("info", "/info/title", '[1,"two",null]')])]))
    # ---------------------------------------------------------------- capture on the correct visit
    titled = wf([start(), {"id": "titled", "name": "Titled", "type": "human-task",
                           "config": {"title": "'Review ' += context.id", "body": "Item ${context.id}", "description": "d"},
                           "position": POS},
                 {"id": "untitled", "name": "Untitled", "type": "human-task", "config": {"description": "d"}, "position": POS},
                 end()],
                [edge("e1", "start", "titled"), edge("e2", "titled", "untitled"), edge("e3", "untitled", "end")], "wf")
    cs.append(case(
        "history.title-and-body.captured-at-entry-per-node",
        RP, [cmd_start(titled, {"id": "A-1"}), cmd_complete("second", None, output={"id": "B-2"})],
        flat(visits("second", ["start", "titled", "untitled"]),
             eq("second", "/state/history/1/title", "Review A-1"), eq("second", "/state/history/1/body", "Item A-1"),
             eq("second", "/state/history/2/title", "Untitled"), absent("second", "/state/history/2/body"),
             absent("second", "/state/history/0/title"), absent("second", "/state/history/0/body"),
             eq("second", "/state/context", {"id": "B-2"})),
        description="Title and body are captured at entry: later context changes do not rewrite an earlier visit.",
        provenance=[src(T, "recordsComputedTitleOnTheHumanTaskHistoryEntryOnly"),
                    src(B, "recordsResolvedBodyOnHistoryOnlyWhenABodyIsConfigured")]))
    loop = wf([start(), {"id": "task", "name": "Task", "type": "human-task",
                         "config": {"title": "'Pass ' += context.pass", "body": "Pass ${context.pass}"}, "position": POS},
               end()],
              [edge("e1", "start", "task"), edge("again", "task", "task", "context.pass < 3", 0),
               edge("done", "task", "end", default=True)], "wf")
    cs.append(case(
        "history.title-and-body.loop-visits-capture-their-own-values",
        RP, [cmd_start(loop, {"pass": 1}), cmd_complete("p2", "task", output={"pass": 2}),
             cmd_complete("p3", "task", output={"pass": 3})],
        flat(visits("p3", ["start", "task", "task", "end"]),
             eq("p3", "/state/history/1/title", "Pass 1"), eq("p3", "/state/history/2/title", "Pass 2"),
             eq("p3", "/state/history/1/body", "Pass 1"), eq("p3", "/state/history/2/body", "Pass 2"),
             eq("p3", "/state/history/1/output", {"pass": 2}), eq("p3", "/state/history/2/output", {"pass": 3})),
        description="Each loop visit records the title/body rendered from the context at that entry."))
    loop_in = wf([start(), {"id": "task", "name": "Task", "type": "human-task",
                            "config": {"title": "'Pass ' += context.pass", "body": "Pass ${context.pass}",
                                       "inputs": {"p": "context.pass"}}, "position": POS},
                  end()],
                 [edge("e1", "start", "task"), edge("again", "task", "task", "context.pass < 3", 0),
                  edge("done", "task", "end", default=True)], "wf")
    cs.append(case(
        "history.title-and-body.info-reflects-current-context-across-loop-visits",
        RP + H, [cmd_start(loop_in, {"pass": 1}), cmd_info("i1", "human-task"),
                 cmd_complete("p2", "task", output={"pass": 2}),
                 cmd_complete("drift", "task", status="pending", output={"pass": 9}),
                 cmd_info("i2", "human-task")],
        flat(eq("i1", "/info/title", "Pass 1"), eq("i1", "/info/body", "Pass 1"), eq("i1", "/info/inputs", {"p": 1}),
             visits("drift", ["start", "task", "task"]),
             eq("drift", "/state/context", {"pass": 9}),
             eq("drift", "/state/history/1/title", "Pass 1"), eq("drift", "/state/history/1/body", "Pass 1"),
             eq("drift", "/state/history/1/input", {"p": 1}),
             eq("drift", "/state/history/2/title", "Pass 2"), eq("drift", "/state/history/2/body", "Pass 2"),
             eq("drift", "/state/history/2/input", {"p": 2}),
             eq("i2", "/info/title", "Pass 9"), eq("i2", "/info/body", "Pass 9"), eq("i2", "/info/inputs", {"p": 9})),
        description="Each loop visit keeps its entry-time title, body and inputs; info resolves against the current "
                    "context after a pending completion changes it."))
    # ---------------------------------------------------------------- recorded inputs
    inputs_wf = wf([{"id": "start", "name": "Start", "type": "start", "config": {"inputs": [inp("id")]}, "position": POS},
                    {"id": "action", "name": "Action", "type": "action",
                     "config": {"actionType": "overwrite", "inputs": {"theId": "context.id", "limit": 5}}, "position": POS},
                    {"id": "task", "name": "Task", "type": "human-task", "config": {"inputs": {"theId": "context.id"}},
                     "position": POS}, end()],
                   [edge("e1", "start", "action"), edge("e2", "action", "task"), edge("e3", "task", "end")], "wf")
    cs.append(case(
        "history.inputs.start-action-and-human-inputs-as-of-entry",
        H, [cmd_start(inputs_wf, {"id": "original", "extra": 1}), cmd_complete("done", None, output={})],
        flat(eq("done", "/state/context", {"id": "changed", "extra": 1}),
             eq("done", "/state/history/0/input", {"id": "original"}),
             eq("done", "/state/history/1/input", {"theId": "original", "limit": 5}),
             eq("done", "/state/history/2/input", {"theId": "changed"}), absent("done", "/state/history/3/input"),
             eq("start", "/executorCalls/0/inputs", {"theId": "original", "limit": 5})),
        description="START records declared values only; ACTION and HUMAN_TASK visits record inputs resolved at their own entry.",
        host={"executors": {"overwrite": script(result("completed", {"id": "changed"}))}},
        provenance=[src(HI, "recordsStartAndActionInputsAsOfEntry")]))
    bad = wf([start(), {"id": "task", "name": "Task", "type": "human-task",
                        "config": {"inputs": {"bad": "this is not valid !!!"}}, "position": POS}, end()],
             [edge("e1", "start", "task"), edge("e2", "task", "end")], "wf")
    cs.append(case(
        "history.inputs.unresolvable-inputs-record-nothing",
        H, [cmd_start(bad, {})],
        [absent("start", "/state/history/1/input"), absent("start", "/state/history/0/input"),
         eq("start", "/state/history/1/nodeId", "task")],
        provenance=[src(HI, "unresolvableInputsRecordNothing")]))
    cs.append(case(
        "history.inputs.preserved-through-wire-round-trip",
        ["runtime-host-v1", "runtime-wire-v1"],
        [cmd_start(inputs_wf, {"id": "original", "extra": 1}), {"id": "persist", "op": "roundTrip"},
         cmd_complete("done", None, output={})],
        flat(eq("persist", "/state/history/1/input", {"theId": "original", "limit": 5}),
             eq("persist", "/state/history/2/input", {"theId": "changed"}),
             eq("done", "/state/history/0/input", {"id": "original"}), eq("done", "/state/history/2/input", {"theId": "changed"}),
             eq("done", "/state/history/2/title", "Task")),
        host={"executors": {"overwrite": script(result("completed", {"id": "changed"}))}},
        provenance=[src(HI, "recordsStartAndActionInputsAsOfEntry")]))
    cs.append(case(
        "history.title-and-body.preserved-through-wire-round-trip",
        ["routing-pending-v1"],
        [cmd_start(titled, {"id": "A-1"}), {"id": "persist", "op": "roundTrip"},
         cmd_complete("second", None, output={"id": "B-2"})],
        [eq("persist", "/state/history/1/title", "Review A-1"), eq("persist", "/state/history/1/body", "Item A-1"),
         eq("second", "/state/history/1/title", "Review A-1"), eq("second", "/state/history/1/body", "Item A-1")]))
    return cs
