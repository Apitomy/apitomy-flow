# Flow engine TCK test migration matrix

Companion to the [implementation plan](2026-12-14-python-engine-tck.md) and
[design](../specs/2026-12-14-python-engine-tck-design.md).

This is a source-family inventory at `249d646e95cc9b75debbcdabcb03f895c9482537`, not a claim that migration
has happened. Task 01 expands it into method/title-level `conformance/tck/v1/migration-map.json` entries.
Task 19 audits every entry against actual shared assertions. Newly added tests must be inventoried too.

## 1. Coverage accounting rules

The objective is shared behavioral definitions, not a common programming language for every native test.
Move inputs, operation sequences, and expected JSON-observable results into the TCK. Keep small native tests
for runtime-specific mechanisms. A test containing both kinds must be split rather than assigned wholesale
to whichever category makes the coverage percentage larger.

The reviewed inventory identifies distinct `behaviorIds`. Multiple parameter rows or duplicate native tests
for one behavior do not inflate the denominator. A behavior is shared when its expected outcome is owned by
a fixture and the independent comparator executes it against every applicable implementation. A native
test reading shared input while retaining an unrelated copy of expected values is not fully migrated.

Report:

1. Total inventoried behaviors and unmapped/pending count.
2. Eligible JSON-observable behaviors and percentage backed by shared fixtures; target at least 90%.
3. Cases/behaviors executed in all three implementations.
4. Cases/behaviors executed only by the production-runtime pair, Java/Python.
5. Language-specific/native behaviors, with explicit reasons.
6. Required capabilities with zero cases, which are failures.
7. Per-profile cases not applicable, intentional deviations, and tracked defects separately.

No target percentage permits omitting a mandatory runtime capability. A profile with only happy-path tests
is incomplete even if its numerical sharing target is met.

## 2. Existing shared fixtures

Paths in this section are relative to `conformance/`.

| Existing source | New family/profile | Preserve or expand |
| --- | --- | --- |
| `expressions.json` | `expressions`; common/subset/Jakarta | Values, strict conditions, invalid versus unsupported syntax, both validation sites, current `+=` support |
| `routing.json` | `lifecycle`, `parallel`, `serialization`; pending routing | Every checkpoint, contexts, branch IDs, ordered join arrivals, visited sequence, literal inputs and aliases |
| `validation.json` | `validation` | Duration-specific browser differences and exact code/severity/site |
| `budgets.json` | `budgets` | Fresh advancement budget, repeated resumes, exact/excess limits, Step/Run invariance |
| `fork-budgets.json` | `budgets`, `parallel` | Per-child MOVE cost, reversed declarations/priority, retained failure prefix and history |
| `parallel-topology.json` | `topology`, `parallel` | Acceptance/rejection, conditional paths, nested joins, loops, both completion orders |
| `workflow-v1.schema.json` | `definitions` | Structural wire schema stays separate from semantic validation |
| `config-v1.json` | `definitions`, `validation` | Built-in configs, omission/null distinctions, positions, extensions, new current fields |
| `config-invalid-v1.json` | `definitions`, `validation` | Shape rejection before traversal, exact problem identities |
| `content-revision.json` | `document-tools` | RFC 8785 numbers/key order, layout exclusion, exact hashes |
| `changesets.json` | `document-tools` | Every operation/error, atomicity, cascades, unset, rename, ordering, revision conflict |

Existing legacy wrappers must remain until the new runner proves equal or stronger assertions. Where a
legacy format is retained temporarily, its loader must carry source provenance into the case report.

## 3. Java test families

Paths below are relative to `engine/src/test/java/io/apitomy/flow/`.

| Existing test source | Shared cases to create/migrate | Applicability | Native checks retained |
| --- | --- | --- | --- |
| `engine/ConformanceTest.java` | Existing expression/routing/budget/duration vectors | All three with profiles | Jackson-specific conversion details not expressed by wire assertions |
| `engine/ConditionEvaluatorTest.java` | EL values, coercion, access, strict routing, malformed syntax | Common/subset/Jakarta split | Java bean/Jackson tree native access where needed |
| `engine/WorkflowEngineStartTest.java` | Valid/invalid start, required inputs, terminal start→end, initial context | Java/Python; selected browser cases | Native API exception identity/type where not normalized |
| `engine/WorkflowEngineCompleteTest.java` | Completion status/eligibility, output/context/history, repeated calls | Java/Python; completed mock subset in browser | Same-object no-op guarantees |
| `engine/AsyncActionNodeTest.java` | PENDING entry, partial output, resume, required output, retries | Java/Python; parked completed subset in browser | Executor object lifetime details |
| `engine/WaitNodeTest.java` | Wait metadata, parking/resume, duration failures | Java/Python; browser explicit auto-advance variant | Native Duration object contracts |
| `engine/WorkflowEngineParallelTest.java` | Fork/join, branch completion orders, nested regions, terminal sibling effects | All three when pending-compatible | Native branch collection immutability |
| `engine/ParallelRegionsTest.java` | Topology classification and invalid regions | All three | Cache mechanics if present |
| `engine/ParallelTopologyTest.java` | Shared topology corpus, synchronous/pending executions | All three, runtime-specific execution variants | Native-only helper behavior |
| `engine/WorkflowEngineErrorTest.java` | Retry/transition/fail, no edge, missing executor, limits, malformed extension results | Java/Python | Java cause identity and JVM Error propagation |
| `engine/WorkflowEngineStructuredErrorTest.java` | All phases, field/expression IDs, callback order, handler failure, retained diagnostics | Java/Python | Suppressed exception object identity, Java-specific legacy handler dispatch |
| `engine/WorkflowEngineEligibilityTest.java` | Every info/match/completion eligibility boundary | Java/Python | Same-reference return on no-op |
| `engine/WorkflowEngineContextKeyTest.java` | Output aliases, undeclared keys, nulls, history results | All three where simulator applies mappings | Java map implementation specifics |
| `engine/WorkflowEngineHumanTaskOutputTest.java` | Labels/widgets/options/defaults/aliases and actual enforcement boundaries | Java/Python; browser metadata via definition tests | Native metadata collection immutability |
| `engine/WorkflowEngineHumanTaskTitleTest.java` | Expression title, fallback, history-at-entry, repeated visits | All three where observable | Native object string formatting outside portable scope |
| `engine/WorkflowEngineHumanTaskBodyTest.java` | Template escaping/parsing, null/error/fallback, history body | All three with formatting variants | Java-specific object rendering |
| `engine/WorkflowEngineHistoryInputTest.java` | START declared values, resolved ACTION/HUMAN inputs, failed resolution, loop visits | Java/Python; browser verified subset | Retained snapshot ownership |
| `engine/WorkflowEngineEventCorrelationTest.java` | Type check, match predicates, multiple branches, false on errors | Java/Python | None beyond API-boundary native tests |
| `engine/WorkflowEngineCorrelationKeyTest.java` | Subscription/event scopes, key equality/null/errors, lookback metadata | Java/Python; config preservation in browser | Java-only scalar/object formatting |
| `engine/WorkflowEngineReceiveEventOutputMappingsTest.java` | Mapping pre-merge context, empty mappings, atomic errors, history/context result | All three for supported expressions | Jackson-tree input access |
| `engine/ReceiveEventTimeoutTest.java` | Timeout edge, normal delivery, stale no-op, parallel siblings, loops, validation/wire | Java/Python runtime; all-three validation/wire | No-op reference identity |
| `engine/LoanApprovalEndToEndTest.java` | Full host-scripted workflow, checkpoints, happy/failure outcomes, persistence | Java/Python; separate pending-compatible browser scenario | Host fixture implementation details |
| `engine/WorkflowEngineOwnershipTest.java` | JSON-observable input/output retention assertions | Java/Python shared intent | Native mutation attempts, callback/executor retained references |
| `engine/GraphReuseTest.java` | Same-ID revised definitions produce correct graph results, stable ordering | All three semantics | Weak identity caches, concurrent publication, opaque values |
| `engine/ArchitectureBenchmarkTest.java` | No benchmark migration into semantic TCK | Native benchmark | All timing/warmup/diagnostic measurements |
| `validation/WorkflowValidatorTest.java` | Every code/severity/site, graph/config/expression phase interaction | All three with explicit dialect/duration differences | Direct Java malformed-record construction boundaries |
| `validation/WorkflowBoundaryTest.java` | Malformed JSON/shape preflight, optional fields, extensions | All three | Java constructor versus decoder-specific exceptions |
| `model/WorkflowSerializationTest.java` | Supplied field preservation, wire enum/default/null/omission behavior | All three definitions; Java/Python instances | Jackson annotations and implementation-specific model methods |
| `model/WorkflowInstanceModelTest.java` | Legacy-null defaults, branches/arrivals/history round trips | Java/Python | Builder behavior, record equality, ownership |
| `model/NodeConfigTest.java` | Typed defaults/nullability, extensions, wrong shape | All three definitions; Java/Python typed APIs | Java sealed-record mechanics |
| `model/JsonOwnershipTest.java` | Shared JSON ownership scenarios where serializable | Java/Python shared intent | Jackson tree deep copies, POJONode, object identity, structural sharing |
| `model/ReceiveEventInfoTest.java` | Metadata defaults and wire-observable values | Java/Python | Native immutable value object construction |
| `model/EventLookbackTest.java` | run-start/none/positive duration, invalid combinations | Java/Python; browser supported strings | Java Duration representation |
| `model/OutputDefinitionTest.java` | Effective context keys and output metadata | Java/Python; browser metadata fixtures | Native record methods/immutability |
| `changeset/ContentRevisionTest.java` | Existing vectors plus raw/typed document normalization differences | All three document tools | Jackson typed-record overload behavior |
| `changeset/ChangeSetConformanceTest.java` | Existing op/error vectors, atomicity and ordering | All three document tools | Native JsonNode copy boundaries |

`TestWorkflows.java` is test input construction support, not a semantic test suite. Its workflow builders can
help produce reviewed fixture inputs, but must not remain a competing source of TCK expected outcomes.

## 4. Browser/TypeScript families

Paths below are relative to `ui/src/`.

| Existing source | Shared migration | Native checks retained |
| --- | --- | --- |
| `simulation/conformance.test.ts` | All existing vectors and browser-specific expression/validation outcomes | Browser-only import/edit preservation helpers when not engine semantics |
| `simulation/elEvaluator.test.ts` | Lexer/parser/coercion/access/laziness/unsupported cases in subset profile | Internal parser unit tests that improve fault localization |
| `simulation/textTemplate.test.ts` | Segment parsing/classification/rendering, escaping and malformed templates | Implementation-local helper invariants |
| `simulation/simulate.test.ts` | Routing, pending mocks, context/history, branches, starts, Step/Run | Simulator canvas overlays and browser-specific state conveniences |
| `simulation/parallelRegions.test.ts` | Common graph classification and invalid regions | WeakMap/object-identity reuse mechanics |
| `simulation/parallelTopology.test.ts` | Existing topology executions and completion orders | Simulator-only overlay/state assertions |
| `validation/validateWorkflow.test.ts` | All engine-relevant diagnostics with profile differences | UI host-validation integration behavior |
| `validation/receiveEventTimeout.test.ts` | Timeout shape/edge validation | Editor-specific validation display behavior |
| `utils/workflowBoundary.test.ts` | Raw import shape, defaults, unknown fields, extensions | Browser import UX result shape |
| `utils/workflowIo.test.ts` | Definition parsing/serialization, expression preservation | Browser file presentation/export helpers |
| `utils/workflowIo.layout.test.ts` | Lossless supplied positions, definition wire cases | Layout generation/position heuristics |
| `utils/lookback.test.ts` | Supported lookback strings and rejection | UI choices/labels/formatting |
| `utils/correlationKey.test.ts` | Correlation key config interpretation/preservation | Editor form-state behavior |
| `utils/nodeInputs.test.ts` | Definition/history input semantics where observable | UI formatting and display summaries |
| `utils/humanTaskSummary.test.ts` | Metadata semantics only if shared runtime contract | Human-readable card summaries |
| `changeset/contentRevision.test.ts` | Canonicalization/hash/layout vectors | Browser library integration mechanics |
| `changeset/changesets.conformance.test.ts` | Every existing shared change-set vector | Client-specific application wrappers |
| `changeset/validationDelta.test.ts` | Only document-tool semantics also in Java/Python | UI warning-delta presentation |

Everything else in UI hooks, components, editor reducer, graph layout, menus, selection, rendering,
accessibility, packed consumers, and Playwright remains native unless task 01 identifies a genuine shared
engine behavior. Do not report those tests as failed migration opportunities or remove them to improve a
ratio. Pure TypeScript simulator tests run under Vitest; real browser contracts continue under Playwright.

## 5. Mandatory new shared regression cases

These are required beyond format-converting the old corpus. They protect failure modes introduced by
multi-language maintenance and by the TCK itself.

### Expression and data boundary

- Strict true versus 1 versus string true; numeric coercion must not accept Python bool as a number.
- Negative remainder, exponent syntax, zero division, non-finite tagged observations.
- Distinguish absent key, explicit null, empty string, false, zero, empty object, and empty array.
- Whole-expression parsing with invalid syntax in an unexecuted lazy branch.
- `+=` precedence, chained concatenation, null operand failure, number/boolean formatting.
- Unicode quoted keys and unsupported unquoted Unicode identifiers.
- Java-only method/static calls/lambdas evaluated in Java and rejected explicitly in Python/browser.
- Python/browser numeric edge semantics characterized separately from common Jakarta results.
- Template escaped delimiters, nested quoted braces, object rendering differences, null/error behavior.

### Execution and persistence

- Every completion order for a small two-branch fork, plus nested joins and conditional region paths.
- Exact 100-unit versus 101-unit budgets with partial fork failure state and repeated resumptions.
- Local action eleven-attempt retry boundary, routing retry without duplicate action side effects.
- Failed input resolution before executor lookup and before host execution.
- Missing required ACTION output rejected before alias mapping; PENDING partial output accepted.
- Every event mapping evaluates against pre-merge context; later mapping error leaves no partial merge.
- Empty receive-event mappings do not leak event fields into context.
- Callback order and snapshot state, first listener throwing without suppressing subsequent listeners.
- Recovery handler throw/malformed response retains both diagnostics without recursive handling.
- Timeout versus event completion, parked siblings, loop re-entry, and host-owned activation limitation.
- History input/title/body captured on the correct visit and preserved through wire round trips.
- Java→Python/Python→Java continuation with partial joins and nanosecond timestamps.
- Same-engine controls for every cross-engine resume case.

### Harness integrity

- Missing adapter capability cannot turn a required failing case into a skip.
- Fixture control-field typo, duplicate ID, orphan file, unknown deviation, and unmapped behavior fail CI.
- Java or Python bool/number confusion cannot pass the central comparator.
- Wrong branch order, extra visit, missing context key, null/absent confusion, and dropped callback fail.
- Script exhaustion, unused response, leaked state between requests, protocol corruption, timeout, and
  adapter process failure all produce failing reports with the responsible case ID.
- Expected results are never sent to adapters; fake adapter verifies the request boundary.
- Reports from different corpus digests cannot be compared as if they ran the same contract.

## 6. Review checklist before retiring any native semantic test

- [ ] The old source symbol/title is present in the migration map.
- [ ] Each independent old assertion maps to a named behavior and one or more shared case assertions.
- [ ] The expected outcome was reviewed against source/tests rather than auto-approved from a snapshot.
- [ ] The case executes on every applicable profile and reports intentional differences explicitly.
- [ ] Failure assertions still check phase/identity/state/order, not just that something threw or failed.
- [ ] Serialization and callback observations use actual production APIs.
- [ ] Language-only assertions remain covered natively.
- [ ] Removing the old wrapper changes no production behavior and does not reduce effective coverage.

## 7. Completion evidence

Recorded at task 19 completion (template fields filled with the measured values).

```text
Corpus digest (identity of record): 05c84ef9016bf42a1705ff6ffe7772ba50aa1bbebd4417b89c05b10c07f3d218
Corpus revision: corpus as of 0b2c7637ed8d852aa9c1c08da90e524aead48d95 (last commit touching conformance/)
Inventory source revision: working tree at 0b2c763 (flow-tck inventory scans the checked-out sources)
Inventoried distinct behaviors: 1252 (1032 migration records)
Eligible JSON-observable behaviors: 761
Shared eligible behaviors and percentage: 757 (99.47%)
All-three shared behaviors: 498 (cases applicable to all three: 527)
Java/Python shared behaviors: 245 (cases Java/Python only: 280); single-profile shared: 14 (cases: 29)
Native-only behaviors with reviewed reasons: 491 (reasons in migration-map.json; counts in coverage.json)
Eligible but unshared (jsonObservable native): 4 - raw instance wire field assertions
  (workflowInstanceRoundTrips, instanceStatusSerializesAsLowerCase, serializesActiveBranchesToJson) and
  legacy wire without activeBranches (deserializesLegacyJsonWithoutActiveBranches)
Pending/unmapped behaviors: 0
Required cases passing per profile: java-runtime-v1 815/815, python-runtime-v1 814/814,
  browser-simulation-v1 548/548
Not-applicable cases per profile and reasons: java 21 (expression-subset not-required 7, simulation-step
  not-applicable 14); python 22 (expression-jakarta unsupported 8, simulation-step not-applicable 14);
  browser 288 (runtime host/recovery/events/wire not-applicable 280, expression-jakarta unsupported 8)
Intentional deviations and tracked defects: intentional 17 (82 cases); tracked-defect 4 (10 cases:
  browser-edge-duplicate-rules, browser-blank-task-description, browser-start-input-default-validation,
  browser-automated-cycle-first-only), no tracking issues filed yet
Interchange directions and passed scenario counts: java->python 13/13, python->java 13/13,
  java->java 13/13, python->python 13/13
Installed wheel/sdist verification: not part of task 19 (CI/packaging task)
Links/paths to JSON, JUnit, and native test reports: .tck/final/{java,python,browser}.{json,xml},
  .tck/final/interchange-*.json, .tck/final/coverage.json, engine/target/surefire-reports,
  vitest/pytest console summaries in .superpowers/sdd/2026-12-14-python-engine-tck/task-19-report.md
```

## 8. Completion notes

### Task 06: runtime execution and recovery scenarios

Every Java runtime family in section 3 from `WorkflowEngineStartTest` through `LoanApprovalEndToEndTest`
(except `ConditionEvaluatorTest`, `GraphReuseTest`, `ParallelRegionsTest` and `ArchitectureBenchmarkTest`,
which are other tasks' scope) now has a disposition. Expectations were written from the Java assertions and
engine source, then run against the Java adapter; every difference was investigated against source before
the case was changed (for example, timeouts fire `nodeCompleted` with an empty result, `RESULT_VALIDATION`
carries `field` `result`/`status`/`output`, and fork children are all entered before any continuation).

| Case file | Cases | Scope |
| --- | --- | --- |
| `cases/lifecycle.json` | 19 authored | start/complete/cancel, callback order and listener isolation, loan approval |
| `cases/actions.json` | 40 | PENDING/partial output, required output, FAILED results, local and routing retries, inputs, extensions, context keys |
| `cases/recovery.json` | 73 | every `WorkflowError.Phase`, transitions, malformed handlers, external FAILED/invalid output, shared budgets |
| `cases/events.json` | 56 | matching, correlation keys, lookback, output mappings, timeouts (runtime, validation, topology, wire) |
| `cases/introspection.json` | 24 | eligibility by kind, siblings, convenience selection, terminal states, unresolved inputs, metadata |
| `cases/history.json` | 43 | title/body scalar, null, failure, escaping, containers, per-visit capture, recorded inputs, wire |
| `cases/parallel.json` | 49 authored | fork/join, async retry and recovery with parked siblings of every kind, shared budget, nested joins |

Migration map: pending records fell from 604 to 419. Runtime records moved to `shared` (165) or `native`
with reasons (20, of which 7 are split records whose JSON-observable parts are shared and whose object
identity, null-key, legacy-dispatch or same-reference assertions stay native). Vocabulary added: the
`nodeInfo` observation contract (lowercase lookback mode, canonical `java.time.Duration` ISO text).
Deviations added: `runtime-instance-identity`, `java-container-text-rendering`; `browser-wait-advances` now
also names the runtime profiles that carry the parking expectation.
