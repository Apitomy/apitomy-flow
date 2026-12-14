# Python Flow engine and shared TCK design

**Status:** implementation-handoff design; no engine implementation is included in this change.

**Companion plan:** [implementation plan](../plans/2026-12-14-python-engine-tck.md).

**Inspected baseline:** `249d646e95cc9b75debbcdabcb03f895c9482537`, on December 14, 2026.
Executors must inspect intervening changes before using this document as an implementation specification.

## 1. Goal and scope

Build a native, embeddable Python Flow engine and a language-neutral technology compatibility kit (TCK).
The TCK owns behavioral examples and expected results for Java, Python, and browser simulation. Small native
adapters execute operations; a single independent runner evaluates shared assertions.

Python implements the current Java engine's execution model, with expressions initially matching the
browser's supported dialect. Existing Java and browser behavior must remain intact unless a separately
reviewed bug fix deliberately changes it. The implementation also ports content revisions and change sets
as an optional Python document-tools extra, after the runtime is working.

The following are requirements, not optional stretch goals:

- All six node kinds, structured fork/join, branch-addressed completion, cancellation, and budgets.
- Synchronous host executors, pending actions, recovery, and ordered lifecycle listeners.
- Event matching, explicit correlation keys, lookback metadata, and receive-event timeout delivery.
- Typed configuration views, validation, introspection, human-task titles/body templates, and history inputs.
- Owned JSON snapshots and interoperable workflow definitions.
- Same-engine serialization/resume and Java/Python cross-engine resume for the portable JSON contract.
- Shared positive and negative expression tests, including unsupported-dialect classification.
- Migration accounting for existing semantic tests, with no silent loss of coverage.
- Distribution builds, installed-package tests, CI, and host integration documentation.

Browser simulation remains a simulator. It does not gain a production executor, scheduler, persistence layer,
or recovery-handler API as a prerequisite for this work. Shared tests are maximized by capability, rather
than making every implementation claim every capability.

## 2. Global constraints

- Python minimum version: 3.12.
- Python CI versions: 3.12 and 3.14.
- Python distribution name: `apitomy-flow`; import package: `apitomy_flow`.
- Python project directory: `python/`; independent TCK tooling directory: `tools/tck/`.
- Python runtime core has no third-party dependencies.
- Optional Python extra `document-tools` supplies RFC 8785 canonicalization through `rfc8785`.
- Python development uses `uv`, `pytest`, `ruff`, `mypy`, and `build`; commit project lockfiles.
- TCK tooling uses Python 3.12+, `pytest`, and `jsonschema`; it never imports the Python engine.
- Keep Java's current source compatibility, dependency management, and public API contracts.
- Keep browser simulation's public API and existing Step/Run behavior.
- JSON field names and enum wire values retain the current camelCase/lowercase-hyphenated spellings.
- Python public methods use snake_case; classes use PascalCase; local variables use camelCase.
- Public Python APIs have docstrings and explicit type annotations; indentation is four spaces.
- Markdown prose wraps at 110 characters; tables and structured code examples may exceed that width.
- Catch host `Exception`, not Python `BaseException`; do not swallow process interruption or exit.
- No runtime dependency on Java, Node, a service, or generated Java/Python source translations.
- No real sleeps or timing-sensitive assertions in semantic compatibility tests.
- Do not commit, push, publish, or create PRs unless the executing user's instructions authorize them.

## 3. Source authority and important discoveries

Read these sources before implementing the corresponding behavior:

| Concern | Authoritative existing sources |
| --- | --- |
| Lifecycle and queue | `engine/src/main/java/io/apitomy/flow/engine/WorkflowEngine.java` |
| Inputs, result validation, output mapping | `engine/src/main/java/io/apitomy/flow/engine/NodeValueResolver.java` |
| Recovery decisions | `engine/src/main/java/io/apitomy/flow/engine/RecoveryPolicy.java` |
| Topology | Java `ParallelRegions.java`; `ui/src/simulation/parallelRegions.ts` |
| Shape and semantics | Java `WorkflowShape.java`, `WorkflowValidator.java`; `ui/src/validation/` |
| Expression dialect | `ui/src/simulation/elEvaluator.ts`, its tests, and `conformance/expressions.json` |
| Template parsing | Java `TextTemplate.java`; `ui/src/simulation/textTemplate.ts` |
| Runtime wire | Java model records and Jackson annotations; `ui/src/types/instance.ts` |
| Ownership | `engine/OWNERSHIP.md`, `JsonSnapshots.java`, ownership tests |
| Config | `NodeConfig.java`, `conformance/config-v1.json`, `conformance/config-invalid-v1.json` |
| Document tools | Java `changeset/`; `ui/src/changeset/`; existing shared vectors |
| Current guarantees | `conformance/README.md`, `docs/developer-guide/engine-errors.md` |

Specific traps at the inspected baseline:

1. `conformance/README.md` still describes concatenation as unsupported, but `+=` is supported by the
   browser evaluator and current fixtures. Code and executable cases take precedence over stale prose.
2. Browser startup applies missing start-input defaults. Java validates required inputs but does not apply
   those defaults. Python initially follows Java runtime behavior; encode the browser difference.
3. Browser WAIT nodes advance immediately; Java/Python WAIT nodes park. Browser ACTION nodes always park.
4. Existing budget fixtures deliberately substitute browser WAIT nodes for Java synchronous ACTION nodes.
   Preserve and label this transformation; it is not identical-workflow conformance.
5. `SimState` is not `WorkflowInstance`. Do not deserialize one as the other.
6. Empty receive-event output mappings merge no event data. An older `NodeConfig` comment suggests a flat
   merge, but `NodeValueResolver.mergeOutput` and its tests establish the actual contract.
7. Receive-event timeouts and correlation keys exist in current code and must not be omitted from the port.
8. A timeout API identifies a node, not a durable activation token. It cannot distinguish an old timer
   from a new activation after a loop re-enters the same node; the host owns stale-delivery protection.
9. Human-task required-output metadata does not imply the runtime enforces it like ACTION required outputs.
   Preserve actual Java behavior; do not add stricter Python validation accidentally.
10. Optional history fields, terminal cursors, and callbacks have nuanced defaults. Source comments alone
    are insufficient; characterize them with Java observations and hand-reviewed expected results.

## 4. Compatibility profiles

Profiles are immutable, versioned contract declarations in `conformance/tck/v1/profiles.json`. They are not
adapter-controlled skip lists. The runner verifies each adapter's declared capabilities against this file.

Implementation profile IDs are `java-runtime-v1`, `python-runtime-v1`, and `browser-simulation-v1`.
The table below lists their capabilities; case `requires` lists capability IDs, while variant `profiles`
lists implementation profile IDs. Required capabilities form a conjunction, not an alternative list.

| Profile/capability | Java | Python | Browser |
| --- | --- | --- | --- |
| `definition-v1` | Required | Required | Required |
| `expression-common-v1` | Required | Required | Required |
| `expression-subset-v1` | Not required | Required | Required |
| `expression-jakarta-v1` | Required | Unsupported | Unsupported |
| `template-v1` | Required | Required | Required, explicit rendering differences |
| `validation-v1` | Required | Required | Required, explicit existing differences |
| `routing-pending-v1` | Required | Required | Required |
| `parallel-v1` | Required | Required | Required |
| `simulation-step-v1` | Not applicable | Not applicable | Required |
| `runtime-host-v1` | Required | Required | Not applicable |
| `runtime-recovery-v1` | Required | Required | Not applicable |
| `runtime-events-v1` | Required | Required | Not applicable |
| `runtime-wire-v1` | Required | Required | Not applicable |
| `document-tools-v1` | Required | Required with extra installed | Required |

`expression-common-v1` covers values confirmed equivalent across all three. `expression-subset-v1` pins
browser/Python parsing, coercion, and evaluation, including known Java differences. A common fixture can
also exercise the subset profile; do not duplicate its source data.

Unsupported EL examples are executable negative tests in Python/browser, not skipped tests. Java evaluates
their positive Jakarta expectations. Syntax classification is conservative: `unsupported` does not certify
valid Jakarta EL. Python uses browser-style validation warnings for unsupported expression syntax and
throws a distinct expression error when evaluation is attempted. Preserve each call site's existing failure
policy: routing/input failures enter recovery, event matching returns false, and presentation falls back.

Put cross-dialect rejection cases under the common capability with profile-specific assertions; do not
require `expression-jakarta-v1` on a case that must exercise Python/browser rejection. Java reports parse
validity, not the browser's supported/unsupported classifier; normalize valid Java syntax to `supported`
and malformed Java syntax to `invalid`, with profile variants for conservative subset classification.

### Expression numeric boundary

The initial Python evaluator deliberately implements browser semantics, not Python truthiness or arithmetic.
Use explicit coercion helpers and binary64 arithmetic for expressions. Distinguish booleans from numbers;
in Python, `bool` is an `int` subclass. JavaScript-style remainder differs from Python `%` for negatives.
Zero division, non-finite values, object identity, numeric string coercion, string formatting, and Unicode
comparison require explicit subset cases rather than an assumption of universal Jakarta equivalence.

Portable persisted context contains finite JSON numbers; the common all-engine corpus uses safe integers
and agreed finite results. Standalone expression observations can encode NaN and infinities with typed
result tags. Do not silently serialize them as JSON null. Large-integer/native-object behavior remains
outside the cross-engine guarantee and receives explicit profile documentation.

Use the browser's ASCII identifier restriction initially, while accepting Unicode quoted keys and strings.
Do not use Python `eval`, `exec`, arbitrary attribute access, or calls into host objects to implement EL.
Java retains full EL; this project does not remove or replace it.

## 5. TCK architecture

### 5.1 One corpus and one assertion implementation

Keep the current `conformance/*.json` files readable by existing tests while migrating. Add a versioned
directory:

```text
conformance/tck/v1/
    README.md
    case.schema.json
    protocol.schema.json
    manifest.json
    profiles.json
    deviations.json
    migration-map.json
    cases/
        expressions.json
        templates.json
        definitions.json
        validation.json
        topology.json
        lifecycle.json
        actions.json
        parallel.json
        recovery.json
        events.json
        introspection.json
        history.json
        budgets.json
        serialization.json
        document-tools.json
    harness-cases/
        assertions.json
        protocol.json
```

All paths are relative to the repository root unless the file explicitly documents another base.
`manifest.json` lists every case file, schema version, stable case ID, and required coverage category.
Each case declares capabilities and contains inputs, operations, and hand-authored expectations. IDs are
semantic names such as `runtime.recovery.routing-retry-does-not-reexecute`, never array indexes.

The runner lives in `tools/tck/src/flow_tck/`. It loads and validates cases, selects profile expectations,
starts adapters, compares observations, and writes machine-readable and human-readable results. It does not
import engine packages, reproduce routing algorithms, or derive expectations from the implementation under
test. There is no shared executable engine implementation hidden inside the harness.

### 5.2 Adapter transport

Adapters are test-only JSON Lines subprocesses. Each input line receives exactly one response line. Stdout
contains protocol JSON only; diagnostics go to stderr. Protocol version is `1`.

Requests have `protocolVersion`, `requestId`, and `operation`. Supported operations are:

- `describe`: identify adapter, implementation revision, protocol version, and capabilities.
- `execute`: execute a complete case program with no expected values in the request.
- `export`: execute a prefix and return the unnormalized runtime instance wire document.
- `import`: deserialize supplied runtime wire and execute a suffix using supplied host scripts.

Each execute request is isolated: new engine, executor counters, listener registrations, and recovery
scripts. Reusing the subprocess must not leak data between requests. Responses echo request IDs and contain
either observations or a protocol error. An expected engine exception is an observation, not a protocol error.
Adapter crashes, malformed output, timeouts, unknown fields/operations, and missing observations fail the run.

Default request timeout is 30 seconds, configurable only in runner invocation. The runner kills the child
process group on timeout and reports stderr and the case ID. Limit transport output to 16 MiB per response;
oversized output fails clearly. This prevents a broken adapter from hanging CI or corrupting report streams.

### 5.3 Program commands

Case programs use a finite command vocabulary, not embedded language code:

| Command | Inputs | Observation |
| --- | --- | --- |
| `expression` | source, context, optional event | classification, typed value or error, strict condition |
| `template` | source, context | classification, parsed segments, rendered text or error |
| `validate` | workflow JSON | problem code/severity/node/edge/field tuples |
| `definitionRoundTrip` | workflow JSON | exported JSON, boundary error if any |
| `topology` | workflow JSON | ordered forks/joins/arrivals and structural problems |
| `start` | workflow, context, instanceId | normalized checkpoint |
| `complete` | nodeId or sole-node selection, result | checkpoint or call error |
| `cancel` | none | checkpoint |
| `timeout` | nodeId | checkpoint or call error |
| `matchesEvent` | optional nodeId, event | boolean |
| `eventKey` | nodeId, event | string or null |
| `info` | kind, optional nodeId | typed introspection result or null/error |
| `roundTrip` | none | same-engine restored checkpoint |
| `step` / `run` | none | browser checkpoint |
| `revision` | raw workflow JSON | revision hash |
| `applyChanges` | raw workflow JSON, change set | result/error and resulting document |

The runner statically verifies command/capability compatibility. A browser adapter cannot synthesize a
runtime result for a capability it does not implement. Runtime `start` advances to quiescence; browser
`start` calls start plus run for shared routing cases. Browser step-specific cases explicitly request
`executionMode: "step"`, preserving the initial running state and subsequent Step commands.

### 5.4 Scripted hosts

Only Java/Python adapters install scripted executors and recovery handlers. A case's `host` object contains:

- `executors`: action-type keys, each with an ordered `responses` array and optional `repeatLast`.
- Executor response variants: `{kind: "result", status, output}`, `{kind: "throw", message}`, and
  `{kind: "malformed", form}`. Forms are `nullResult`, `nullStatus`, and `nonStringOutputKey`.
- `provider`: optional per-action lookup response scripts, with `executor`, `missing`, or `throw` variants.
- `recovery`: ordered responses with `kind: "resolution"`, action and optional targetNodeId; `throw`;
  or `malformed` forms `nullResolution`, `nullAction`, `unexpectedTarget`, `missingTarget`, `startTarget`.
- `listeners`: ordered named observers, optionally throwing on a named callback.

Script exhaustion is a harness error, not a fabricated FAILED result. Catch and report harness errors at
the adapter boundary even if the engine catches the executor exception. Assert all scripted responses
were consumed unless the case explicitly lists an expected unused suffix. This detects unexpected work.

Adapters record actual executor calls, resolved inputs, recovery diagnostics, and listener observations.
Never read expected output while executing a host script. Malformed values such as a non-string map key
are constructed natively from the named variant; JSON cannot represent them directly.

### 5.5 Observations and comparison

Observations are ordered by command ID. Runtime checkpoints can expose:

```json
{
    "commandId": "park",
    "state": {
        "status": "waiting",
        "currentNodeId": "approve",
        "context": {},
        "activeBranches": [{"branchId": "root", "nodeId": "approve"}],
        "joinArrivals": {},
        "history": [
            {"nodeId": "start", "branchId": "root", "completed": true},
            {"nodeId": "approve", "branchId": "root", "completed": false}
        ]
    },
    "executorCalls": [],
    "recoveryCalls": [],
    "callbacks": []
}
```

Normalize browser `blocked` to contract `waiting`, but do not normalize away genuine state differences.
Normalize missing optional fields to null only at explicitly listed model paths; never globally normalize
context/config keys. Preserve array order, branch identity, join arrival order, and repeated history visits.
Timestamps become presence/completion flags in behavioral checkpoints. Wire tests preserve timestamp text
and precision. Do not compare random UUIDs when a case has not supplied an instance ID.

Assertions use JSON Pointer paths with explicit operators: `equals`, `containsFields`, `absent`, `present`,
`matchesPattern`, and `length`. `equals` is recursively type-aware: true is not 1, arrays are ordered, object
key order is ignored, and finite JSON 1 and 1.0 are equal. `containsFields` is opt-in for documented wire
normalization only; it is not the default for state, context, or history. `absent` differs from null.
No arbitrary assertion expressions or executable fixture code are permitted.

Errors normalize to category plus available phase/nodeId/edgeId/expression/field. Java exception class names
and Python class names need not match. Human-readable failureReason text is not a stable cross-language
contract. When a budget lacks a structured public code, assert failure status, retained state, and a narrow
message fragment rather than inventing a runtime error code from the expected case.

Standalone expression values use a tagged envelope: `json` with a JSON value, or `nonFinite` with one of
`NaN`, `Infinity`, `-Infinity`. This envelope belongs to the TCK, never to workflow persistence.

### 5.6 Deviations, exclusions, and coverage

Every case is either executed or reported not applicable with a profile reason. No catch-and-skip behavior.
An adapter cannot remove a capability to make a failing test disappear. A profile-specific expected result
must reference a `deviationId` in `deviations.json`, with rationale, source evidence, affected case IDs, and
whether the difference is intentional or a tracked defect. No xfail for required behavior at completion.

`migration-map.json` maps each existing semantic test method/test title to shared case IDs or a justified
native-only category. Splitting one old test into several cases and mapping duplicate tests to one case are
both valid. The source-test inventory and coverage report must reveal unmapped and deleted tests.

Release gates:

- 100% of required profile cases execute and pass for each implementation.
- 100% of inventoried semantic tests have a migration disposition.
- At least 90% of eligible JSON-observable semantic behaviors are backed by shared fixtures, measured from
  the reviewed inventory; every remainder has a specific reason. Count behaviors, not generated test rows.
- Every runtime capability has positive, failure, and resume coverage where those concepts apply.
- Report all-three sharing separately from Java/Python sharing; do not inflate all-three coverage.
- Retain native ownership, exception identity, cache/concurrency, browser UI, and package integration tests.

## 6. Python architecture

### 6.1 Modules

```text
python/src/apitomy_flow/
    __init__.py             # deliberate public exports
    py.typed
    model.py                # workflow, node, edge, instance, history, enums
    config.py               # typed lossless config views and field metadata
    snapshots.py            # recursive ownership, immutable maps/lists, thawing
    serialization.py        # explicit workflow/instance JSON codecs
    temporal.py             # nanosecond Instant/Duration and EventLookback
    graph.py                # immutable adjacency/index, stable priority ordering
    topology.py             # fork/join analysis and diagnostics
    expressions/
        __init__.py         # evaluator public API
        lexer.py            # tokens and unsupported syntax recognition
        parser.py           # immutable AST and full-input parsing
        coercion.py         # explicit browser-compatible scalar operations
        evaluator.py        # lazy evaluation over JSON scope
        templates.py        # template segments, classification, rendering
    validation/
        __init__.py
        shape.py            # raw shape diagnostics before typed traversal
        semantic.py         # graph/config/expression validation phases
    spi.py                  # result/context/protocols/registration
    errors.py               # structured phases and public exceptions
    values.py               # input/output validation and mapping
    recovery.py             # recovery response policy only
    info.py                 # parked-node info records and resolution helpers
    events.py               # correlation/key/timeout metadata helpers
    driver.py               # call-local queue, branch movement, budget accounting
    engine.py               # public lifecycle API and callback orchestration
    document_tools/
        __init__.py
        revision.py         # optional RFC 8785 hashing
        changesets.py       # atomic typed change-set operations
```

This layout separates responsibilities without forcing Java's class layout into Python. `driver.py` owns
advancement, not persistence. `values.py` cannot publish callbacks or schedule recovery. `recovery.py`
cannot mutate state. `events.py` cannot deliver an event automatically. Keep dependencies acyclic: models
and expressions at the bottom; validation/values/info next; driver/engine at the top.

### 6.2 Data and time

Frozen dataclasses alone are insufficient: nested maps/lists must be snapshotted. Implement private owned
map/list wrappers, accepting ordinary input mappings/sequences and returning read-only JSON containers.
Share already-owned subtrees and copy only changed top-level context/history indexes. Serialization thaws
to ordinary JSON data; exported dictionaries are detached. Preserve absent config keys versus explicit null.

The portable public payload type is recursive JSON. Host opaque immutable objects may be retained in the
native API following Java's ownership policy, but cannot be persisted or evaluated as JSON objects. Report
serialization failures explicitly. Do not promise Java-object/Python-object interoperability.

Represent timestamps and durations without losing Java nanoseconds: immutable `Instant(epochSeconds,
nanoAdjustment)` and `Duration(totalNanoseconds)` value types, with parsing/formatting helpers. Optional
`datetime`/`timedelta` conversions must reject precision loss by default or require an explicit rounding
choice. Core wire decoding accepts Java ISO instant strings with up to nine fractional digits. Preserve
legacy optional fields without inventing runnable branches from old snapshots.

Default runtime clock uses `time.time_ns`; an optional clock callable permits deterministic Python tests.
Do not modify Java's public clock API solely to compare timestamps. Signed/case-insensitive Java duration
forms receive Java/Python tests; browser duration differences remain explicit.

### 6.3 Public API shape

`WorkflowEngine` takes `executor_provider`, ordered `listeners`, optional `error_handler`, and keyword-only
`clock`. Expose these methods:

```python
start_workflow(workflow, initial_context=None, instance_id=None) -> WorkflowInstance
complete_node(workflow, instance, node_id, result) -> WorkflowInstance
complete_current_node(workflow, instance, result) -> WorkflowInstance
cancel_workflow(workflow, instance) -> WorkflowInstance
on_receive_event_timeout(workflow, instance, node_id) -> WorkflowInstance
resolve_expression(expression, context) -> object
matches_event(workflow, instance, event, *, node_id=None) -> bool
evaluate_event_key(workflow, node_id, event) -> str | None
get_action_info(workflow, instance, node_id=None) -> ActionInfo | None
get_human_task_info(workflow, instance, node_id=None) -> HumanTaskInfo | None
get_receive_event_info(workflow, instance, node_id=None) -> ReceiveEventInfo | None
get_wait_info(workflow, instance, node_id=None) -> WaitInfo | None
```

The plan supplies full type signatures at the API task. `NodeExecutor` exposes `action_type()` and
`execute(context)`. `ExecutorProvider.from_list()` snapshots registrations and rejects duplicates/invalid
types. Python's error-handler protocol has one structured `handle_error` entry point; Java's historical
legacy callback adapter is not copied into the new Python API. Listener methods mirror Java lifecycle
events with snake_case names and default no-op implementations.

### 6.4 Execution invariants

- Call-local iterative queue; no recursive recovery driver and no worker threads.
- Stable ascending edge priority; declaration order breaks ties. Timeout edges are excluded from normal
  selection and fork detection.
- Branch IDs and join arrival ordering match Java; nested forks preserve their existing identity rules.
- Exactly 100 driver units per advancement, shared across branches; each fork child MOVE costs one.
- Local executor retry limit is ten retries after the initial attempt, not ten total attempts.
- External completion resumes the addressed branch only; unanswered siblings remain parked.
- Required ACTION outputs are checked before renaming and merge; PENDING output may be partial.
- Event mappings see one pre-merge context and commit atomically; no mappings mean no event-data merge.
- Routing RETRY repeats routing, not the completed action. Non-action external RETRY waits for delivery.
- Listener exceptions are logged and swallowed independently; host recovery errors fail once.
- CANCELLED/FAILED/COMPLETED no-op contracts and retained branches/history match Java.
- Human-task title failure falls back to name; body parsing failure falls back to description; failed/null
  embedded values render empty according to the existing presentation contract.
- Timers, deduplication, persistence, event storage, and host-side concurrency stay host responsibilities.

For template object/array rendering, Python initially follows the browser's compact JSON form. Java uses
`String.valueOf`, which can produce map/list text instead. Record this deliberate presentation deviation;
scalar portable title/body cases remain shared. Historical title/body strings are preserved verbatim during
interchange, even when a subsequent newly entered task renders a container differently by profile.

## 7. Wire interoperability and document tools

Bidirectional Java/Python resume tests must exchange real adapter-produced instance JSON, not reconstructed
expected snapshots. Include pending actions, nested parallel arrivals, event mappings, timeout paths,
history input/title/body, and recovery after resume. Run Java→Python, Python→Java, Java→Java, Python→Python.
The receiving host receives fresh scripts appropriate to the continuation; executor implementations are
not serialized. Browser serialization tests round-trip only `SimState`.

Document tools work on raw JSON documents rather than normalized model round trips. Canonical hashing must
retain authored omission/null distinctions, strip only node layout as the current contract specifies, and
use RFC 8785 number/key ordering. `json.dumps(sort_keys=True)` is not an implementation of that standard.
Install the optional extra in the document-tools TCK job; absence of the extra must not break core imports.

## 8. Delivery and review

Build the TCK foundation against existing Java/browser behavior before using it to verify Python. Migrate
fixtures by semantic family, retaining old tests until replacement coverage is demonstrated. A discrepancy
requires investigation; do not regenerate golden expectations to make a new implementation pass.

The companion plan defines dependency-ordered tasks, exact files, commands, review gates, and parallel work
boundaries. Runtime release requires all mandatory tasks, the reviewed migration inventory, and CI evidence.
Additional Jakarta EL support, an async executor API, browser runtime parity, and future engine languages
are separate projects. The TCK should accommodate them through additive profiles, not speculative code now.
