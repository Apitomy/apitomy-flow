# Apitomy Flow TCK v1 contract

This directory is the versioned, language-neutral conformance corpus shared by the Java engine, the browser
simulation and the Python engine. Expected results live here; adapters only execute programs and report
observations. The independent runner in `tools/tck/` evaluates assertions. It never imports an engine.

Paths in `manifest.json` are relative to this directory (`"pathBase": "manifest-directory"`). Paths cited in
`deviations.json` and `migration-map.json` are relative to the repository root.

## Files

| File | Purpose |
| --- | --- |
| `case.schema.json` | Closed vocabulary for case files, manifest, profiles, deviations and migration map |
| `protocol.schema.json` | JSON Lines adapter requests/responses (protocol version 1) |
| `manifest.json` | Every case file, its category and its stable case IDs; required coverage categories |
| `profiles.json` | Immutable capability declarations for `java-runtime-v1`, `python-runtime-v1`, `browser-simulation-v1` |
| `deviations.json` | Every profile-specific expectation's rationale and source evidence |
| `migration-map.json` | One record per inventoried native test method/title or generated test family |
| `cases/*.json` | Case files (`{"schemaVersion": 1, "cases": [...]}`) |
| `harness-cases/*.json` | Runner self-test vectors (comparator, protocol); not conformance cases and not in the manifest |
| `legacy-characterization.json` | Engine-derived values pinned for cases generated from `conformance/*.json` (see below) |

## Case envelope

```json
{
    "id": "expression.common.numeric-string-addition",
    "requires": ["expression-common-v1"],
    "program": [{"id": "evaluate", "op": "expression", "source": "context.amount + 2",
                 "context": {"amount": "40"}}],
    "assertions": [{"at": "evaluate", "path": "/value", "op": "equals",
                    "value": {"kind": "json", "value": 42}}]
}
```

- `id`: dotted semantic name, unique across the corpus. Never an array index.
- `requires`: capability IDs from `profiles.json`. They form a conjunction. A case applies to a profile only
  when every required capability has status `required` in that profile; otherwise the case is reported as not
  applicable with the profile's status as the reason.
- `host`: optional scripted host (`executors`, `provider`, `recovery`, `listeners`) for runtime adapters. Its
  vocabulary is closed; see `case.schema.json#/$defs/host`.
- `program`: ordered commands. Each command has a unique `id` and an `op` from the closed command vocabulary
  (`expression`, `template`, `validate`, `definitionRoundTrip`, `topology`, `start`, `complete`, `cancel`,
  `timeout`, `matchesEvent`, `eventKey`, `info`, `roundTrip`, `step`, `run`, `revision`, `applyChanges`).
  Each op accepts only its own fields. `start.parkActions: true` makes every action without an executor or
  provider script park with a `pending` result (runtime adapters record the call in `executorCalls`; the
  browser simulator always parks actions). `step.untilSettled: true` repeats single steps while the
  simulation is `running` and observes the final state. `roundTrip` is valid under `runtime-wire-v1` and
  `routing-pending-v1`: runtime adapters round-trip the wire instance, the browser its `SimState`.
  `timeout.kind` selects the host's timeout call: `receive-event` (default) or `human-task`.
- `assertions`: base assertions that apply to every applicable profile. Operators are `equals`,
  `containsFields`, `absent`, `present`, `matchesPattern`, `length`, `containsElement` (some array element
  is type-aware-equal to `value`) and `noElementMatching` (no array element is an object whose fields include
  all of `value`'s fields, compared type-aware); paths are JSON Pointers into the
  observation of the command named by `at`.
- `variants`: optional profile-specific additions. Each has `profiles`, a `deviationId` from
  `deviations.json`, and `assertions`. Variants only add assertions. Two effective assertions on the same
  command/path must be identical, so alternative outcomes live entirely in variants, never in base entries.
- `interchange`: optional runtime-wire continuation (needs `runtime-wire-v1`) with `program`, optional
  `host` and `assertions` targeting continuation commands. See "Runtime wire interchange" below.

Control objects are closed (`additionalProperties: false`); a misspelled or misplaced field fails loading.
Workflow, context, event, result output, document and change-set payloads stay open JSON so host extensions
are never closed off by this schema.

## Observation contract

Adapters reply with one observation per command, keyed by `commandId`. The shapes below are
language-neutral and schema-typed in `protocol.schema.json` `$defs`; the runner rejects any response that
does not conform (`invalid-response`). Adapters conform to this contract, never the other way round.

| Field | `$defs` entry | Shape |
| --- | --- | --- |
| `value` | `typedValue` | `{"kind": "json", "value": ...}` or `{"kind": "nonFinite", "value": "NaN" \| "Infinity" \| "-Infinity"}` |
| `segments` | `templateSegment` | `{"kind": "literal" \| "expression", "text"}` |
| `problems` | `validationProblem` | `{code, severity: "error" \| "warning", nodeId, edgeId, field}`; absent identities are explicit `null` |
| `topology` | `topology` | `forks [{nodeId, joinNodeId}]`, `joins`, `joinArrivals {join: [edgeId]}` in edge order, `problems [{code, nodeId}]` |
| `state` | `checkpoint` | see below |
| `executorCalls` | `executorCall` | `{actionType, nodeId, inputs, response}` |
| `recoveryCalls` | `recoveryCall` | see below |
| `callbacks` | `callback` | `{listener, callback, status, nodeId?, edgeId?, resultStatus?, output?, error?, threw?}` |
| `error` | `normalizedError` | `{category, phase?, code?, nodeId?, edgeId?, expression?, field?, message?}` |
| `info` | `nodeInfo` | action, human-task, receive-event or wait info for an eligible parked node, or `null` |

A value with no JSON form is never encoded: the adapter omits `value` and reports an `unrepresentableValue`
harness error.

### Validation problem order

`problems` follow each engine's validation phase order, but the relative order of problems reported for
different source nodes within a phase (for example `NO_DEFAULT_EDGE` or `DUPLICATE_EDGE_PRIORITY` on two
nodes) is unspecified: Java groups edges in a `HashMap`, while the Python engine uses declaration order.
Cases must not pin cross-source order; use `containsElement`/`noElementMatching`, or index-based
assertions only where every problem concerns a single source or the order is otherwise phase-determined.

### Checkpoint

Required: `status` (`running`, `waiting`, `completed`, `failed`, `cancelled`), `currentNodeId` (string or
null), `context`, `activeBranches [{branchId, nodeId}]`, `joinArrivals`, `failureReason` (string or null) and
`history`. Optional: `instanceId`, `workflowId`. Each history visit requires `nodeId`, `branchId`,
`edgeId` (string or null), `completed` (timestamp reduced to a flag) and `output` (object or null); `input`,
`title`, `body` and `assignees` are present only when the engine recorded them. All values are read from the actual
instance; adapters never derive them from topology or rewrite terminal cursors.

The browser adapter maps its `SimState` onto this shape: `blocked` is reported as `waiting`, visits carry no
timestamps (so `completed` comes from the simulator's own visit state), and a `SimError` message becomes
`failureReason` without a structured phase. This is a normalization of an equivalent state, not an exemption:
outcomes the simulator genuinely cannot produce are expressed as named per-case deviations.

### Node info

`info` is `null` when the addressed node (or, without `nodeId`, every active branch) is not an eligible parked
node of the requested kind. Otherwise it is one of four closed shapes: action `{nodeId, nodeName, actionType,
resolvedInputs, expectedOutputs}`, human task `{nodeId, nodeName, description, inputs, outputs, title, body,
assignees, timeout}`,
receive event `{nodeId, nodeName, eventType, matchExpressions, outputMappings, lookback, subscriptionKey,
timeout}` and wait `{nodeId, nodeName, duration}`. Human-task outputs carry effective metadata (label and
widget defaults applied); action `expectedOutputs` are reported as declared. `lookback.mode` is `run-start`,
`none` or `duration`.

Durations (`lookback.duration`, `timeout`, wait `duration`) are either `null` or ISO-8601 text in the
canonical form of `java.time.Duration.toString()`. This is the language-neutral wire format for every
adapter: hours, minutes and seconds only, days folded into hours (`P1D` becomes `PT24H`, `PT120M` becomes
`PT2H`, and `PT10M` stays `PT10M`). The source spelling in the definition is not echoed back.

### Host call records

Calls are those made during the observed command (not cumulative). `executorCall.inputs` are the resolved
inputs actually delivered to the executor. `executorCall.response` is one of `result`, `throw`,
`nullResult`, `nullStatus`, `nonStringOutputKey`, `exhausted` (script ran out) or `invalid` (response
outside the vocabulary).

`recoveryCall` requires `phase` (lower-hyphenated `WorkflowError` phase: `input-resolution`,
`executor-lookup`, `execution`, `result-validation`, `output-validation`, `output-mapping`,
`edge-condition`, `edge-selection`, `error-handler`), `nodeId`, `edgeId`, `expression`, `field`,
`handlerNodeId`, `resultStatus` (`completed`/`failed`/`pending`/null), `hasCause`, `suppressedCount` and
`response` (`fail`, `retry`, `transition`, `throw`, `nullResolution`, `nullAction`, `unexpectedTarget`,
`missingTarget`, `startTarget`, `exhausted`, `invalid`). When `hasCause` is true, `causeCategory` is
`scripted` (a scripted throw), `harness` (a script fault) or `engine` (any other cause); `causeMessage` is
present only for scripted causes. Native cause identity stays in native tests.

### Error categories

`normalizedError.category` is closed. `phase` is required for `workflow-error` and forbidden otherwise.

| Category | Meaning | Java mapping | Python mapping |
| --- | --- | --- | --- |
| `definition` | workflow JSON cannot be read as a definition | Jackson read failure | codec/model error |
| `validation` | semantic validation rejected the definition | `WorkflowValidationException` | validation exception |
| `invalid-argument` | an argument to a public call is invalid | `IllegalArgumentException`, `NullPointerException` | `ValueError`, `TypeError` |
| `invalid-call` | the call is not allowed in the instance's state | `IllegalStateException` | ineligible-state error |
| `expression` | an expression failed to evaluate | `ConditionEvaluationException` | expression error |
| `template-syntax` | a template cannot be parsed | `TextTemplate` parse failure | template parse error |
| `change-set` | a change set was rejected (`code` = change-set error code, `field` = `ops/<index>`) | `ChangeSetResult.Rejected` | rejected result |
| `workflow-error` | structured runtime failure with `phase` | `WorkflowError` | structured runtime error |
| `scripted` | a scripted host `throw` surfaced unchanged | scripted failure | scripted failure |
| `harness` | adapter could not map the failure | anything else, plus an `adapterFailure` harness error | anything else |

### Harness errors

`harnessErrors[].kind`: `scriptExhausted`, `unusedResponses`, `invalidScript` (unknown response `kind`,
`form`, status or action), `unsupportedCommand` (command or input the profile cannot express, e.g.
`step`/`run` in runtime profiles, or `complete.result.error`, which runtime `NodeResult`s cannot carry),
`unrepresentableValue` and `adapterFailure`. Any harness error fails the case.

## Validation rules beyond JSON Schema

`flow_tck.corpus.load_corpus` additionally rejects duplicate case IDs, duplicate command IDs within a case,
unknown capabilities, unknown or uncovered deviations, unknown or inapplicable variant profiles, assertions
on unknown commands, conflicting overlapping assertions, applicable profiles with no expectations, case files
missing from the manifest, manifest entries without files, and manifest case IDs that disagree with files.
An `interchange` continuation additionally needs `runtime-wire-v1`, unique command IDs, commands and host
sections covered by `requires`, and assertions on its own commands only.

The corpus digest is SHA-256 over the relative path and canonical JSON bytes (sorted keys, compact
separators, UTF-8) of the manifest, every referenced case file, both schemas, profiles and deviations.
Formatting changes do not alter the digest; any content change does. The migration map is not part of the
digest.

## Cases migrated from the legacy corpus

Cases whose `provenance` names a file in `conformance/` (outside `tck/`) are generated by
`flow_tck.legacy.expand_legacy`, a format converter over a closed registry of legacy formats (an unknown file
fails). Regenerate with `uv run --project tools/tck python -m flow_tck legacy --write`; the same command
without `--write` (and the `tools/tck` tests) reports drift. Hand-authored cases in the same files are kept.

Expected values come from the legacy fixtures or the assertions their legacy runners made. Where a legacy
runner obtained a value from an engine at test time, it is pinned in `legacy-characterization.json` by
`tools/tck/scripts/characterize_legacy.py`, which requires the Java and browser adapters to agree (or records
both values as profile variants with a deviation). Generated cases re-assert every pinned value, and the
tests check pinned parallel histories against the legacy visit counts. Budget workflows are materialized per
profile by `materialize_budget_fixture`; the browser's ACTION→WAIT substitution is deviation
`budget-automatic-node-substitution` and counts as equivalent-control-flow coverage.
`harness-cases/migrated-regressions.json` holds recorded observations of migrated cases plus mutations
(missing branch, extra visit, leaked unselected output, changed arrival order, boolean/number confusion)
that must make those cases fail.

## Hand-authored runtime cases

The runtime cases in `actions`, `recovery`, `events`, `introspection` and `history`, and the non-legacy
cases in `lifecycle`, `parallel`, `expressions`, `templates`, `validation`, `topology` and `document-tools`,
are produced by the authoring builder in `tools/tck/scripts/runtime_cases/`. Edit that builder and rerun `build.py` rather than hand-editing these
cases. Expectations come from reviewed Java tests and source, not from snapshots. `failureReason` may only be
asserted with the budget fragments `transition limit` and `retry limit`. Phases, identities and messages are
asserted through `recoveryCalls`, `callbacks[].error` and `causeMessage`. The `tools/tck` corpus tests enforce
this for every runtime-applicable assertion. Validation cases pin the complete problem list; their expected
lists (`g_validation_expect.py`, `g_boundary_expect.py`) were drafted by `characterize.py` from all three
validators, reviewed against the native assertions, and every per-profile difference names a deviation.

## Runtime wire interchange

`cases/interchange.json` (category `interchange`) is built by `tools/tck/scripts/interchange_cases.py`, which
splits verified runtime cases at a parked checkpoint. `flow-tck run` executes only the prefix program and
its assertions. `flow-tck interchange --from SOURCE --to TARGET` sends the prefix as an `export` request to
the source adapter, then passes the returned `workflow` and `instance` objects unchanged to the target
adapter's `import` with the continuation program and fresh host scripts (executors and scripted
`parkActions` are not serialized). `export` and `import` both answer with `exportResponse`, so the
coordinator also compares the exported and resumed wire: instance `id`, `workflowId` and `createdOn`, and
every field of each previously recorded history visit (`nodeId`, `branchId`, `edgeId`, `enteredOn`, an
existing `completedOn`, `input`, `title`, `body`) must be unchanged, with instants compared as text so
nanoseconds must survive. Every instant in the resumed wire must be valid RFC 3339 UTC text; new instants are
not compared across runtime clocks. Only profiles requiring `runtime-wire-v1` can take part; browser
`SimState` is never runtime wire. Run Java→Java and Python→Python as controls alongside Java→Python and
Python→Java. Reports are written as `interchange-<from>-<to>.json`.

An interchange may instead declare a fixed `seed` (`workflow` and `instance` wire written in the case). Such
a case has no start: `flow-tck run` sends its program as an `import` of the seed, and `flow-tck interchange`
imports the seed on the source adapter, exports the result to the target, and additionally requires every
seeded visit field and instant to survive both hops exactly.
`interchange.wire.nanosecond-timestamps-are-preserved` uses this to import 9-digit fractional instants (one
with a trailing zero) into each runtime and continue a partially joined fork in both directions.

## Scalar text across engines

Values converted to text, such as human-task titles and correlation keys, use each engine's scalar text.
Integer-valued JSON numbers written without a fraction and strings agree; above 2^53 this holds for Java and
Python only, as the browser rounds such integers when it parses the JSON. Float-valued numbers do not: Java
renders `7.0` and `1.0E20`, while Python and the browser render `7` and `100000000000000000000` (deviation
`java-float-scalar-text`, cases `history.title.float-valued-text` and `events.key.float-valued-keys`).
Correlation keys are compared as text. **Hosts that mix Java and Python engines must not rely on
float-valued correlation keys**; use strings or integers written without a fraction.

## Coverage accounting and release gate

`flow-tck inventory` reports the migration matrix section 1 metrics: distinct behaviors, eligible
JSON-observable behaviors and the share backed by shared cases, behaviors executed by all three
implementations versus the Java/Python pair, native-only behaviors by reason, per-profile not-applicable
counts and deviations by kind (`--json PATH` writes them). A native record without cases may set
`jsonObservable: true` to count an eligible behavior that is not yet shared. `inventory --strict` and
`run --strict` fail on pending or unmapped records, a required capability with zero cases, a shared share
below 90%, and (run) a deviation naming no cases.

`flow-tck compare REPORT...` checks reports produced by `run`: every report must carry the digest of the
corpus given by `--root`, have no adapter errors, and pass every case applicable to its profile (errored,
failed, missing or misclassified cases are reported, never skipped). For each case that two or more reports
executed, every base assertion is re-checked and `equals` targets are compared value for value; profile
variants are never compared, so no equivalence is inferred for profile-specific outcomes.

## Generated and metamorphic cases

`parallel.generated.seed-*` cases are materialized by `tools/tck/scripts/runtime_cases/g_generated.py` from a
fixed seed: small series-parallel graphs completed in a seeded order, with expectations from a structural
fork/join model (parked branch counts after every completion, one visit per node, clean completion) and a
serialization round trip after the first completion. Seeds that ever fail are kept in `REGRESSION_SEEDS`.
`tools/tck/tests/test_metamorphic.py` keeps the metamorphic relations encoded in the corpus: layout-only
edits keep the content revision, key order never changes JSON equality, serializing between completions
preserves results, priority ties keep declaration order and Step agrees with Run.

## Migration map

Each record has `sourceId`, `sourceFile`, `sourceSymbol`, `category`, `behaviorIds`, `caseIds` and
`disposition` (`shared`, `native` or temporary `pending`). `native` needs a `reason`; `shared` needs case IDs.
Generated tests (parameterized rows, dynamic factories, loop-generated or template-literal titles) are one
`family` record naming their fixture source and fixture IDs; nothing claims that generated rows were
enumerated from a regular expression. `pending` is allowed during migration and forbidden at acceptance.

Validate the inventory with the command below (`flow_tck inventory --strict` checks it against the
corpus; `tools/tck/scripts/runtime_cases/mapmig.py` refreshes the runtime migration records):

```bash
uv run --project tools/tck pytest tools/tck/tests
```
