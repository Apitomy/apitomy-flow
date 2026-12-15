# Python Flow Engine and Shared TCK Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.
> This document is the handoff for a fresh Opus 5.5 agent or coordinated agents; read the linked design first.

**Goal:** Deliver a native Python Flow engine and a shared, independently asserted compatibility corpus for
Java, Python, and browser simulation, with explicit capability profiles and audited test migration.

**Architecture:** The Python runtime follows Java's stateless synchronous execution model and the browser's
initial EL dialect. A standalone Python TCK runner sends JSON Lines programs to thin native test adapters;
expected results and comparison logic are shared. Runtime-only semantics are shared between Java/Python,
while browser-compatible semantics run in all three without simulating missing production capabilities.

**Tech Stack:** Python 3.12+, uv, pytest, mypy, ruff, standard-library runtime; existing Java/Maven/JUnit;
existing TypeScript/Vitest/browser simulator; JSON Schema; optional Python `rfc8785` document-tools extra.

**Spec:** [Python engine and TCK design](../specs/2026-12-14-python-engine-tck-design.md).

**Migration checklist:** [test migration matrix](2026-12-14-python-engine-tck-migration.md).

## Global Constraints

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

---

## 0. How a fresh agent should use this plan

1. Read the design and migration matrix completely. This plan is implementation work, not a request to
   reopen basic architecture decisions. Escalate genuine contradictions with a minimal reproducer.
2. Read root `CLAUDE.md` and any newer `AGENTS.md` files. Inspect `git status --short` before touching files.
3. Compare HEAD with baseline `249d646e95cc9b75debbcdabcb03f895c9482537`. Reconcile newly added APIs/tests
   into the inventory; do not reset the checkout to the baseline or overwrite other contributors' work.
4. Use the dependency graph below. A partially implemented engine is not a released deliverable.
5. Each task follows red→green→review: add meaningful failing cases, run them, implement the boundary,
   rerun relevant suites/type checks, and record exact evidence. Split a task into small local cycles rather
   than writing its entire implementation before testing.
6. Before removing any existing semantic assertion, point to a passing TCK replacement and update the
   migration inventory. Keep language-specific tests when they test something the TCK cannot observe.
7. Do not silently adjust expected fixtures based on the Python implementation. Java/browser observations
   characterize current behavior; reviewed requirements establish intended behavior.
8. If commits are authorized, create one focused commit per reviewed task, staging only its intended files.
   Suggested commit subjects appear at the task boundaries. Otherwise leave reviewed changes uncommitted.

### Completion report required for every task

```text
Task ID and title:
Files changed:
Behavior/capabilities delivered:
New shared case IDs and migration-map entries:
Native tests retained and why:
Commands run and actual pass/fail results:
Unexpected differences and their deviation IDs:
Remaining dependency blockers:
```

### Command conventions

Commands below run at the repository root unless a working directory is explicitly given. Use the shell
tool's working-directory argument rather than concatenated `cd` commands. `uv run --project tools/tck`
and `uv run --project python` resolve separate project environments. Lockfiles are created during setup;
use `--locked` after creation and in CI. Existing UI commands always run from `ui/`.

All modules under `flow_tck` and `apitomy_flow` below are planned files, not existing commands today.

### Dependency graph and review milestones

```text
01 contract/inventory
 ├─02 runner/assertions/protocol ─03 Java adapter
 │                            └─04 browser adapter
 │                 03+04 ─05 existing-fixture migration ─06 runtime characterization
 └─07 Python models/codecs/time ─08 expressions/templates
                            └─09 topology/validation
                    07+08 ─10 SPI/values/recovery policy
               09+10 ─11 linear runtime ─12 parallel driver
                                12 ─13 recovery/listeners
                         11+08 ─14 introspection/presentation
                       12+14 ─15 events/timeouts
            02+11 ─16 Python adapter; complete after 12–15
                  07+05 ─17 document tools
             06+13+15+16 ─18 cross-runtime resume and ownership
       05+06+16+17+18 ─19 migration audit and stress cases
                    19 ─20 CI, packaging, docs, release gates
```

- **M1:** Tasks 01–06: TCK proves current Java/browser behavior; no Python runtime needed.
- **M2:** Tasks 07–12 and initial 16: Python runs validated linear/parallel workflows.
- **M3:** Tasks 13–18: full Python runtime, document tools, and portable cross-runtime resume.
- **M4:** Tasks 19–20: coverage accounting, installed artifacts, all CI gates, ready for release.

### Multi-agent ownership

The user may assign multiple agents. Do not have agents independently redesign profiles or the transport.
One coordinator owns shared contract changes, integration, and final acceptance.

| Work lane | Tasks | Exclusive ownership while active |
| --- | --- | --- |
| TCK coordinator | 01, 02, 05, 19 | `conformance/tck/`, `tools/tck/`, migration inventory |
| Java adapter | 03, Java half of 06/18 | `engine/src/test/java/io/apitomy/flow/tck/`, test launcher |
| Browser adapter | 04, browser characterization | `ui/tck/`, narrowly scoped UI test support |
| Python foundation | 07–09 | model/config/codecs/time/expressions/validation/topology |
| Python runtime | 10–15 | SPI/values/recovery/driver/engine/info/events |
| Python integration | 16–18 | Python adapter, document tools, interchange tests |
| Integration owner | 20 | root CI/build/docs and release packaging |

After 01–02, Java/browser adapters and Python foundation can proceed independently. After 07, expressions
and graph analysis can proceed independently if interfaces are frozen. Runtime changes to `engine.py`
and `driver.py` are sequential. Agents propose fixture additions to the corpus owner or reserve specific
case files before editing. Separate worktrees are useful when explicitly authorized; no forced merge/reset.

## 1. File and interface map

The design contains the complete Python module map. Additional files introduced by this plan:

```text
tools/tck/
    pyproject.toml
    uv.lock
    src/flow_tck/__init__.py
    src/flow_tck/__main__.py
    src/flow_tck/corpus.py
    src/flow_tck/assertions.py
    src/flow_tck/protocol.py
    src/flow_tck/process.py
    src/flow_tck/runner.py
    src/flow_tck/report.py
    src/flow_tck/inventory.py
    src/flow_tck/legacy.py
    src/flow_tck/interchange.py
    tests/test_corpus.py
    tests/test_assertions.py
    tests/test_protocol.py
    tests/test_process.py
    tests/test_inventory.py
    tests/test_interchange.py
    tests/fake_adapter.py
    adapters.local.json.example
engine/src/test/java/io/apitomy/flow/tck/
    TckAdapterMain.java
    TckProtocol.java
    TckSession.java
    ScriptedHost.java
    Observations.java
    TckAdapterTest.java
engine/tck-adapter.sh
ui/tck/
    adapter.ts
    protocol.ts
    observations.ts
    adapter.test.ts
    protocol.test.ts
ui/tsconfig.tck.json
ui/vite.tck.config.ts
python/tests/
    test_models.py
    test_serialization.py
    test_temporal.py
    test_snapshots.py
    test_expressions.py
    test_templates.py
    test_topology.py
    test_validation.py
    test_spi.py
    test_values.py
    test_recovery_policy.py
    test_engine_linear.py
    test_engine_parallel.py
    test_engine_recovery.py
    test_info.py
    test_events.py
    test_tck_adapter.py
    test_document_tools.py
    test_installed_package.py
python/tck_adapter/
    __init__.py
    __main__.py
    protocol.py
    session.py
    host.py
    observations.py
```

`python/tck_adapter/` is test-only and excluded from the distribution. `flow_tck` must not import it;
communication is through its process. Use a launcher with Python working directory `python/`.
`tools/tck` owns JSON Schema validation; native adapters validate protocol discriminators/types themselves
and never trust malformed input to become a workflow test.

## Task 01: Freeze the TCK contract and inventory current tests

**Depends on:** none. **Deliverable:** validated corpus contract and a complete source-test inventory.

**Files:**
- Create `conformance/tck/v1/{README.md,case.schema.json,protocol.schema.json,manifest.json}`.
- Create `conformance/tck/v1/{profiles.json,deviations.json,migration-map.json}`.
- Create `tools/tck/pyproject.toml`, `src/flow_tck/{__init__.py,corpus.py,inventory.py}`.
- Create `tools/tck/tests/{test_corpus.py,test_inventory.py}` and `tools/tck/uv.lock`.
- Read every source listed in the migration matrix before assigning its disposition.

**Interfaces:**
- `load_corpus(root: Path) -> Corpus`; `Corpus.cases`, `.profiles`, `.deviations`, `.digest`.
- `inventory_sources(root: Path) -> list[SourceTest]`; `SourceTest` includes file, symbol/title, category.
- `validate_inventory(corpus: Corpus, sources: list[SourceTest]) -> list[InventoryProblem]`.
- Corpus hash covers manifest, referenced cases, schemas, profiles, and deviations using deterministic bytes.

- [ ] Create the standalone tooling project with Python `>=3.12`, Hatchling build backend, pytest and
  jsonschema dependencies, and `flow-tck = "flow_tck.__main__:main"` as its eventual CLI entry point.
- [ ] Write failing schema tests for duplicate case/command IDs, unknown capabilities, unknown deviation
  IDs, missing expectation for an applicable profile, unknown commands, and unlisted case files.
- [ ] Define the case envelope precisely; use this complete starter case as a schema acceptance test:

```json
{
    "id": "expression.common.numeric-string-addition",
    "requires": ["expression-common-v1"],
    "program": [{
        "id": "evaluate", "op": "expression",
        "source": "context.amount + 2", "context": {"amount": "40"}
    }],
    "assertions": [
        {"at": "evaluate", "path": "/classification", "op": "equals", "value": "supported"},
        {"at": "evaluate", "path": "/value", "op": "equals",
         "value": {"kind": "json", "value": 42}},
        {"at": "evaluate", "path": "/condition", "op": "equals", "value": false}
    ]
}
```

- [ ] Define schema objects with `additionalProperties: false` at protocol/case-control boundaries.
  Workflow/config/context JSON remains open according to its own schema; do not close host extensions.
- [ ] Add optional `variants`, each with `profiles`, `deviationId`, and `assertions`. Base assertions always
  apply; variants add assertions. Reject overlapping assertions on the same command/path unless identical.
  Profile-specific alternative outcomes therefore live entirely in variants, not conflicting base entries.
- [ ] Define program fields: `workflow` and `context` for start/validate; `source` for expressions/templates;
  `nodeId`, `result`, `event`, `kind`, `executionMode`, `document`, `changeSet` for relevant commands only.
  Define `host` once per case, using the design's closed scripted-host vocabulary.
- [ ] Seed deviations for wait semantics, start defaults, unsupported EL, duration grammar, unknown
  top-level fields, and browser history/diagnostic differences confirmed by tests. Cite exact sources.
- [ ] Inventory Java `@Test`/parameterized methods and Vitest `it`/`test` titles. Dynamic tests need an
  explicit family record plus fixture IDs, not a regex claim that all generated tests were enumerated.
- [ ] Create source records in `migration-map.json` with `sourceId`, `sourceFile`, `sourceSymbol`,
  `behaviorIds`, `caseIds`, and `disposition` (`shared`, `native`, or temporary `pending`). Include a reason
  for native dispositions. `pending` is allowed during migration and forbidden at final acceptance.
- [ ] Run the two new tooling test files:

```bash
uv run --project tools/tck pytest tools/tck/tests/test_corpus.py tools/tck/tests/test_inventory.py
```

  Review the initial inventory manually against the matrix; schema validation alone cannot judge eligibility.

**Gate:** schema rejects misspelled/unused control fields; every existing semantic test family is inventoried.
Suggested commit: `test: define versioned cross-runtime conformance contract`.

## Task 02: Implement the independent runner, assertions, and adapter process boundary

**Depends on:** 01. **Deliverable:** runner verified against deliberately correct and broken fake adapters.

**Files:**
- Create `tools/tck/src/flow_tck/{__main__,assertions,protocol,process,runner,report}.py`.
- Create `tools/tck/tests/{test_assertions,test_protocol,test_process}.py`, `tests/fake_adapter.py`.
- Create `conformance/tck/v1/harness-cases/{assertions,protocol}.json`.
- Create `tools/tck/adapters.local.json.example`; update `tools/tck/pyproject.toml`.

**Interfaces:**
- `assert_observation(actual: object, assertion: Assertion) -> None` raises `AssertionMismatch`.
- `AdapterProcess(command: Sequence[str], cwd: Path, timeout: float)` supports `request(dict) -> dict`.
- `run_cases(corpus: Corpus, adapters: Sequence[AdapterConfig], case_filter: str | None) -> RunReport`.
- CLI: `validate`, `inventory`, `run`, `compare`, and later `interchange` subcommands.

`Assertion` is a frozen dataclass defined in `assertions.py` with fields `path: str`, `op: str`, and
`value: object = None`. Corpus assertions additionally carry `at` to select the command observation;
the runner removes `at` when constructing the comparator's `Assertion`. `AssertionMismatch` subclasses
`AssertionError` and includes the failing pointer and typed expected/actual values.

- [ ] Add the central comparator tests before its implementation:

```python
def test_boolean_is_not_a_number() -> None:
    with pytest.raises(AssertionMismatch):
        assert_observation(True, Assertion(path="", op="equals", value=1))


def test_null_is_not_absent() -> None:
    with pytest.raises(AssertionMismatch):
        assert_observation({"x": None}, Assertion(path="/x", op="absent"))


def test_numeric_wire_representation_is_not_semantic() -> None:
    assert_observation({"x": 1.0}, Assertion(path="/x", op="equals", value=1))
```

- [ ] Implement RFC 6901 pointer escaping (`~0`, `~1`), root pointer, arrays, missing sentinel, and all six
  assertion operators. Type-check numbers before boolean subclasses; recursively compare finite numbers.
  Do not use Python dictionary equality as the whole JSON comparator.
- [ ] Add fake-adapter modes for invalid JSON, extra stdout, wrong requestId, duplicate response, exit,
  timeout, oversized response, missing capability, unknown observation ID, and an intentionally wrong result.
- [ ] Implement subprocess lifecycle, one response per request, concurrent stderr draining, bounded output,
  cleanup on exceptions, and per-request timeout. Test two sequential cases in one process for isolation.
- [ ] Request format:

```json
{
    "protocolVersion": 1,
    "requestId": "expression.common.numeric-string-addition",
    "operation": "execute",
    "caseId": "expression.common.numeric-string-addition",
    "program": [{"id": "e", "op": "expression", "source": "42", "context": {}}],
    "host": {}
}
```

- [ ] Strip `assertions`, `variants`, and migration metadata before sending requests. Adapters receive only
  inputs and host scripts. Verify stripping with a fake adapter that rejects any expectation fields.
- [ ] Implement selection from centrally configured profiles; unsupported cases are explicit `notApplicable`
  report entries, while unsupported-expression negative tests execute normally.
- [ ] Use `java-runtime-v1`, `python-runtime-v1`, and `browser-simulation-v1` as profile IDs. A successful
  execute response has `protocolVersion`, `requestId`, and `observations`, an array of objects each keyed
  by `commandId`. A protocol failure instead has `protocolError` with `code` and `message`. Describe returns
  `implementation`, `revision`, `profile`, and `capabilities`. Validate every response against its variant.
- [ ] Reports include implementation revision, corpus digest, profile, every case ID/status, failed pointer,
  expected/actual values, deviation IDs, not-applicable reasons, and category totals. JUnit XML includes one
  test case per applicable case; JSON retains all observations for cross-adapter comparison.
- [ ] Implement CLI flags `--adapter`, `--case` (glob), `--report-dir`, `--adapter-config`, `--timeout`,
  `--strict`. `--strict` rejects pending inventory and required unsupported capabilities at release time.
  `validate` accepts `--root`; default root is discovered from the package location, not caller cwd.
- [ ] Define adapter config as JSON objects with `id`, `profile`, `command` string array, and `cwd`.
  Resolve cwd relative to repo root; do not run arbitrary fixture-provided shell commands.
  Default config path is `.tck/adapters.json`; create the local file from the tracked example after builds.
  CI writes it from a checked-in template with explicit executable paths. Missing config is a clear error.
- [ ] Run `uv run --project tools/tck pytest tools/tck/tests` and confirm an injected wrong result makes
  `flow_tck run` exit nonzero. A runner that reports green for zero applicable cases must fail its own tests.

**Gate:** errors in transport, coverage, or comparison cannot become passing/skipped cases.
Suggested commit: `test: add independent TCK runner and adapter protocol`.

## Task 03: Add the Java test adapter without changing production semantics

**Depends on:** 02. **Deliverable:** actual Java API observations over the protocol.

**Files:**
- Create all six Java TCK files in the file map and `engine/tck-adapter.sh`.
- Modify `engine/pom.xml` only for test-adapter classpath/build support if needed.
- Create `engine/src/test/java/io/apitomy/flow/tck/ScriptedHostTest.java`.

**Interfaces:**
- `TckAdapterMain.main(String[] args)` reads/writes protocol lines.
- `TckSession.execute(JsonNode request) -> ObjectNode` creates a fresh session.
- `Observations.checkpoint(WorkflowInstance instance) -> ObjectNode` exports actual state.
- `ScriptedHost` provides executor provider, error handler, listeners, and append-only call observations.

- [ ] Add a test that sends `describe`, a linear pending workflow, then an expression request to one
  adapter process. Assert valid JSON responses and no leaked executor calls from the prior request.
- [ ] Compile the adapter with existing test dependencies. Prepare a runtime classpath using Maven's
  dependency plugin with `includeScope=test`; keep generated files under ignored `engine/target/`.
  Launcher must use `exec java ... TckAdapterMain`; Maven preparation runs separately, never on stdout
  after the JSON Lines protocol starts. Do not add runtime dependencies to the published engine artifact.
- [ ] Implement expression, template, definition round-trip, validation, topology, and runtime commands
  by invoking existing public production methods. Serialize with Jackson 3 `JsonMapper`.
- [ ] `TextTemplate` is package-private. Create a test-only
  `engine/src/test/java/io/apitomy/flow/engine/TckTemplateProbe.java` in that package to expose segment
  parsing/rendering to the adapter. Do not make production internals public or duplicate the parser.
  Java expression classification uses `ConditionEvaluator.isValid`; it does not claim subset classification.
- [ ] Native scripts create actual `NodeResult`, `ErrorResolution`, provider failures, and listener callbacks.
  Record resolved inputs from `NodeExecutionContext`, not by independently evaluating configured inputs.
- [ ] For structured errors, record phase, identities, message category, original cause presence, and
  suppressed-cause count where relevant. Preserve native exception identity assertions in native tests.
- [ ] Check script consumption after execution even if the engine converted a harness exception into a
  FAILED instance. Report harness errors separately from observed workflow failures.
- [ ] Implement observation fields from actual history, activeBranches, joinArrivals, and callbacks.
  Do not derive joined branches from topology or rewrite terminal cursor values to fit the browser.
- [ ] Verify launch and adapter tests with `./mvnw -B -Dtest='TckAdapterTest,ScriptedHostTest' test`
  from `engine/`; then run the runner against the starter corpus with `--adapter java`.

**Gate:** no production Java behavior changes; deliberately bad executor script produces harness failure.
Suggested commit: `test: expose Java engine through the shared TCK adapter`.

## Task 04: Add the browser-simulation adapter and native protocol tests

**Depends on:** 02. **Deliverable:** Node-hosted adapter invokes the exact browser modules.

**Files:**
- Create `ui/tck/{adapter,protocol,observations}.ts` and matching test files in the map.
- Create `ui/tsconfig.tck.json`, `ui/vite.tck.config.ts`.
- Modify `ui/package.json`, `ui/vitest.config.ts`, and ESLint configuration only to cover adapter code.
- Modify `.gitignore` for `ui/.tck-dist/` and local TCK reports if absent.

**Interfaces:**
- `executeRequest(request: ExecuteRequest): AdapterResponse`.
- `normalizeSimulation(state: SimState): JsonObject`.
- `npm run build:tck` builds `.tck-dist/adapter.mjs`; `node .tck-dist/adapter.mjs` starts the adapter.

- [ ] Write protocol tests proving `runtime-recovery-v1` is not claimed and unknown commands fail.
- [ ] Bundle the adapter as a Node ESM executable using existing Vite tooling, leaving Node built-ins
  external. Include a dedicated typecheck command `npx tsc -p tsconfig.tck.json --noEmit`.
- [ ] Extend Vitest's explicit include list with `tck/**/*.test.ts`; the current configuration includes
  only `src/**/*.test.{ts,tsx}`. Extend lint inputs and Node types for this directory as well.
- [ ] Import `elEvaluator.ts`, `textTemplate.ts`, `simulate.ts`, `parallelRegions.ts`, validation,
  workflow IO, and change-set modules directly. Do not copy their implementations into `ui/tck/`.
- [ ] Implement shared start as start+run; step mode exposes raw start then explicit steps. Complete maps
  only a supported completed mock to `resumeSimulation`; runtime PENDING/FAILED result semantics remain
  capability-gated. Reject an incompatible command instead of dropping its status field.
- [ ] Map `SimMock.output` to event mapping input. Do not substitute the informational `SimMock.event`.
- [ ] Normalize `blocked` to `waiting`; preserve original state in optional debug output. Keep browser
  current-node/history differences visible to profile-specific assertions.
- [ ] Add same-engine `JSON.stringify`/parse round trips for `SimState`. Do not claim runtime-wire support.
- [ ] Capture expression non-finite values before JSON serialization using the tagged envelope.
- [ ] Run `npx vitest run tck/adapter.test.ts tck/protocol.test.ts`, `npx tsc --noEmit`, and
  `npx tsc -p tsconfig.tck.json --noEmit` from `ui/`. Build and run the starter TCK with `--adapter browser`.

**Gate:** adapter uses production simulator functions; Step and Run remain separately testable.
Suggested commit: `test: connect browser simulation to the shared TCK`.

## Task 05: Migrate existing conformance fixtures without weakening assertions

**Depends on:** 03, 04. **Deliverable:** existing shared vectors run through the central comparator.

**Files:**
- Create `tools/tck/src/flow_tck/legacy.py` and `tools/tck/tests/test_legacy.py`.
- Populate `conformance/tck/v1/cases/{expressions,definitions,validation,topology,budgets}.json`.
- Populate routing cases in `cases/{lifecycle,parallel,serialization}.json`.
- Update manifest, deviations, migration-map, and `conformance/README.md`.
- Retain existing `ConformanceTest.java`, topology tests, and Vitest conformance tests initially.

**Interfaces:**
- `expand_legacy(source: Path) -> list[Case]` is a deterministic migration utility, not a runtime engine.
- `materialize_budget_fixture(parameters: BudgetParameters, profile: str) -> JsonObject` produces explicit
  workflow documents; its outputs and profile substitutions are reviewable test data.

- [ ] Wrap or convert every vector in expressions, routing, validation, budgets, fork-budgets,
  parallel-topology, config-valid/invalid, content-revision, and changesets. Preserve expected values.
- [ ] Prefer references to legacy data during transition rather than maintaining two manually edited copies.
  Manifest entries may use `legacySource` and a named closed `legacyFormat`; unknown formats fail.
  `expand_legacy` converts format only, never computes expected engine results.
- [ ] For budget cases, produce and store/inspect the concrete profile workflow before dispatch. The known
  ACTION→WAIT browser substitution requires deviation `budget-automatic-node-substitution` and is reported
  as equivalent-control-flow coverage rather than same-document coverage.
- [ ] Turn unsupported EL rows into Python/browser negative expectations and Java positive expectations.
  Move `+=` into the supported profile and fix stale conformance prose.
- [ ] Preserve strict ordering and retained failure state in fork-budget cases; do not reduce assertions to
  final status alone. Assert pre-resume and post-resume checkpoints with serialization before completion.
- [ ] Add comparator regression fixtures showing that a missing branch, extra node visit, leaked unselected
  output, changed arrival order, or boolean/number confusion fails the migrated case.
- [ ] Run original Java conformance/topology/config/document tests and original UI conformance tests, then
  `uv run --project tools/tck python -m flow_tck run --adapter java --adapter browser --report-dir .tck/m1`.
- [ ] Compare old test assertions with new ones in the migration map. Retire duplicate wrappers only after
  all their assertions have replacements; keep specialized native assertions beside TCK cases.

**Gate:** all original vectors accounted for, both adapters pass, no accidental comparison relaxation.
Suggested commit: `test: migrate existing conformance vectors to the versioned TCK`.

## Task 06: Characterize full runtime behavior as shared scripted-host cases

**Depends on:** 03, 05. **Deliverable:** Java-backed runtime oracle cases ready for Python.

**Files:**
- Populate `cases/{actions,recovery,events,introspection,history,lifecycle,parallel}.json`.
- Expand `ScriptedHost.java`, `Observations.java`, and their tests only as protocols require.
- Update protocol schema, deviations, migration map, and the migration matrix's completion notes.

**Interfaces:** use frozen program and scripted-host vocabulary from 01–03. Extend it only with a concrete
case demonstrating a missing observable boundary, and add protocol tests in every adapter.

- [ ] Migrate the matrix's runtime groups in small batches: start/completion; action results; recovery;
  callbacks; info eligibility; event matching/keys/lookback; timeouts; history/title/body.
- [ ] For each group, write expectations by reading existing assertions, run Java, investigate differences,
  and review the expected trace. Do not snapshot a whole Java response as an unquestioned golden.
- [ ] Include this host response shape in the action-retry family:

```json
{
    "executors": {
        "charge": {"responses": [
            {"kind": "throw", "message": "temporary failure"},
            {"kind": "result", "status": "COMPLETED", "output": {"receipt": "r-1"}}
        ]}
    },
    "recovery": {"responses": [{"kind": "resolution", "action": "RETRY"}]},
    "listeners": [{"name": "audit"}]
}
```

- [ ] Pin retries by invocation count and resolved input sequence. Add a routing retry case that proves
  executor invocation count remains one after action completion; cover exact local retry boundary.
- [ ] Cover missing/throwing providers, null results/status, non-string output keys, required ACTION output,
  malformed handler resolutions, handler throw, original diagnostic retention, and listener isolation.
- [ ] Cover all `WorkflowError.Phase` values from the current enum rather than a hand-counted subset.
  Compare identities and categories, leaving native cause-object identity checks in JUnit/pytest.
- [ ] Add normal event delivery versus timeout, no-op stale delivery while not parked, multiple receive
  branches, loop re-entry, timeout-edge validation, and timeout without configured edge.
- [ ] Add human-title/body scalar, null, failure, JSON-object rendering, escaping, and history capture cases.
  Keep browser-specific expectations where actual formatting/history differ.
- [ ] Add info methods for wrong node type, no active branch, terminal state, multiple parked branches,
  unresolved inputs, and convenience-method first eligible branch selection.
- [ ] Run Java adapter tests and every new case; run browser for any case claiming shared capability.
  `uv run --project tools/tck python -m flow_tck inventory` must show declining pending count.

**Gate:** every runtime category has reviewed expected observations before Python is used as its oracle.
Suggested commit: `test: define shared runtime execution and recovery scenarios`.

## Task 07: Implement Python models, ownership, temporal values, and codecs

**Depends on:** 01. **Deliverable:** installable typed Python core with correct data boundaries.

**Files:**
- Create `python/{pyproject.toml,uv.lock,README.md}` and package `__init__.py`, `py.typed`.
- Create `model.py`, `config.py`, `snapshots.py`, `serialization.py`, `temporal.py`.
- Create model/serialization/temporal/snapshot tests from the file map.
- Update root `.gitignore` for Python caches, virtual environments, build output, and TCK reports.

**Interfaces:**
- `JsonValue = None | bool | int | float | str | list[JsonValue] | dict[str, JsonValue]` for wire data.
- `freeze(value: object) -> object`; `thaw(value: object) -> JsonValue` for owned/native payloads.
- Frozen `Workflow`, `WorkflowNode`, `WorkflowEdge`, `WorkflowInstance`, `HistoryEntry`, `ActiveBranch`.
- `workflow_from_dict(data: Mapping[str, object]) -> Workflow`; `workflow_to_dict(Workflow) -> dict`.
- `instance_from_dict(data: Mapping[str, object]) -> WorkflowInstance`; `instance_to_dict(WorkflowInstance)`.
- `load_workflow(text: str)`, `dump_workflow(workflow)`, `load_instance(text)`, `dump_instance(instance)`.
- `Instant(epochSeconds: int, nanoAdjustment: int)`, `Duration(totalNanoseconds: int)`, `EventLookback`.

- [ ] Set Hatchling packaging, `requires-python = ">=3.12"`, no core dependencies, typed package exports,
  dev dependency group, strict mypy, ruff, and pytest configuration. Choose compatible tool versions and
  lock actual resolutions with uv; do not invent versions without resolving them.
- [ ] Write mutation and codec tests first:

```python
def test_model_owns_nested_context() -> None:
    wire = minimal_instance_wire(context={"items": [{"value": 1}]})
    instance = instance_from_dict(wire)
    wire["context"]["items"][0]["value"] = 9
    assert instance_to_dict(instance)["context"] == {"items": [{"value": 1}]}


def test_nanosecond_timestamp_survives_round_trip() -> None:
    wire = minimal_instance_wire(context={})
    wire["createdOn"] = "2026-12-14T10:20:30.123456789Z"
    assert instance_to_dict(instance_from_dict(wire))["createdOn"] == wire["createdOn"]
```

  Define `minimal_instance_wire` in `python/tests/conftest.py` with all current instance fields and a fixed
  ID/status/timestamp. It creates input data only; expectations remain in each test.
- [ ] Inventory every Java record component and JSON annotation; include optional history input/title/body,
  edge `isTimeout`, model enum wire names, and legacy-null branch/join normalization.
- [ ] Implement frozen data containers and recursive ownership. Native objects remain opaque immutable host
  references; reject cycles and non-JSON serialization explicitly. Share privately owned subtrees safely.
- [ ] Config views preserve raw authored key presence/nulls/extensions. Accessors apply defaults without
  rewriting the wire. Reject wrong types rather than using truthiness/coercion; `required=1` is not true.
- [ ] Preserve nanoseconds in ISO instants and durations; normalize negative instants correctly. Add signed,
  fractional, day/time, malformed, zero, and positive-only timeout/lookback tests. Do not use float seconds.
- [ ] Codec functions use explicit field maps rather than blindly applying `dataclasses.asdict`. Align
  unknown top-level handling with Java for runtime models; raw document tools later retain raw documents.
- [ ] Run `uv run --project python pytest python/tests/test_models.py python/tests/test_serialization.py
  python/tests/test_temporal.py python/tests/test_snapshots.py` as one command line.
- [ ] Run `uv run --project python mypy python/src` and `uv run --project python ruff check python`.

**Gate:** caller mutation/export mutation cannot alter snapshots; nanosecond wire data survives unchanged.
Suggested commit: `feat: add Python workflow models and lossless snapshot codecs`.

## Task 08: Implement browser-compatible expressions and text templates

**Depends on:** 07. **Deliverable:** Python expression semantics proven against browser vectors.

**Files:** create `python/src/apitomy_flow/expressions/` files in the map; expression/template tests.
Add expanded expression and template cases to the reserved TCK case files through the corpus owner.

**Interfaces:**
- `classify_expression(source: str | None) -> Literal["supported", "invalid", "unsupported"]`.
- `resolve_expression(source: str | None, context: Mapping[str, object], event: Mapping[str, object] | None
  = None) -> object`.
- `evaluate_condition(source, context, event=None) -> bool` uses strict boolean result identity.
- `ExpressionError(expression: str, category: str, message: str)` with syntax/evaluation/unsupported kinds.
- `parse_template(source: str) -> tuple[TemplateSegment, ...]`.
- `classify_template(source: str) -> ExpressionSyntax`; `render_template(source, evaluator) -> str`.

- [ ] Port tests before algorithms. Include the current `+=` cases, malformed lazy arms, Unicode bracket
  keys, ASCII identifier classification, unsupported calls/lambdas/collections/assignment, and precedence.
- [ ] Implement lexer→full AST parse→evaluation as separate phases. Entire expressions must parse even
  when a branch is not evaluated; lazy evaluation must not evaluate the unused branch.
- [ ] Explicit tests distinguish Python traps:

```python
def test_routing_requires_boolean_true() -> None:
    assert evaluate_condition("1", {}) is False
    assert evaluate_condition("'true'", {}) is False
    assert evaluate_condition("true", {}) is True


def test_remainder_uses_browser_sign_rule() -> None:
    assert resolve_expression("-5 % 2", {}) == -1


def test_numeric_boolean_coercion_is_rejected() -> None:
    with pytest.raises(ExpressionError):
        resolve_expression("1 ? 'yes' : 'no'", {})
```

- [ ] Implement boolean, numeric, string, equality, relational, property/index, and empty helpers from the
  browser source. Account for null navigation errors, missing keys, numeric index coercion, boolean/number
  type distinction, negative remainder, zero division, non-finite observations, and number-to-string forms.
- [ ] Characterize browser edge cases before labeling them portable: numeric-string hex/exponents,
  whitespace, NaN comparison, object identity, Unicode ordering, and large numbers. Preserve browser/Python
  equivalence where supported; record confirmed Java differences instead of rewriting Java semantics.
- [ ] Restrict scope to context/event and JSON navigation. Unsupported host attribute/call syntax must not
  execute Python behavior. Native opaque objects are not traversable expression beans.
- [ ] Parse templates with escaped `\${`, quote-aware brace matching, nested braces, and empty/unclosed
  expression failures. Render null as empty, JSON containers as compact JSON, and booleans lowercase.
- [ ] Add data-driven local smoke tests and run all expression/template TCK inputs against Python functions
  during development; central three-adapter verification becomes mandatory when 16 is available.
- [ ] Run expression/template pytest files, mypy, ruff, and existing browser expression/template Vitest files
  plus `npx tsc --noEmit` whenever adding browser cases or adjusting its adapter.

**Gate:** no Python eval/exec; all current browser-supported expression fixtures have Python coverage.
Suggested commit: `feat: implement browser-compatible EL evaluation in Python`.

## Task 09: Implement graph indexes, parallel analysis, and validation

**Depends on:** 07, 08 for expression validation. **Deliverable:** Java-compatible graph/config rejection.

**Files:** create `graph.py`, `topology.py`, `validation/{__init__,shape,semantic}.py`; corresponding tests.
Update shared definition/validation/topology cases and migration map with the corpus owner.

**Interfaces:**
- `WorkflowGraphIndex(workflow)` exposes `node(node_id)`, `outgoing(node_id)`, `incoming(node_id)`.
- `analyze_parallel_regions(workflow) -> ParallelAnalysis` with forks, join map, arrival edges, problems.
- `ValidationProblem(code, severity, nodeId=None, edgeId=None, field=None, message=None)`.
- `validate_shape(data: object) -> tuple[ValidationProblem, ...]`.
- `validate_workflow(workflow: Workflow) -> tuple[ValidationProblem, ...]`.
- `WorkflowValidationError(problems)` is defined in `errors.py` and raised by start, not pure validation.

- [ ] Add priority tie/declaration-order tests and same-ID/different-definition tests before caching.
- [ ] Implement immutable adjacency and graph lookup. Initially bind the index to an owned immutable
  workflow or pass it per call; do not recreate Java weak-identity caching unless profiling justifies it.
  Cache by object identity with safe lifetime if added; never by workflow ID/version alone.
- [ ] Port closed-region topology analysis including conditional merges, nested forks, crossing regions,
  external arrivals, cycles/reentry, distinct join incoming edges, and exclusion of timeout edges.
- [ ] Add a rejected topology case asserting the executor call log is empty after failed start.
- [ ] Port validator phases in existing order: shape preflight, graph, connectivity, expressions, typed
  configuration, and topology. Inventory all problem codes and severities from current sources/tests.
- [ ] Raw shape tests must reach shape validation before dataclass construction can hide malformed input.
  Distinguish parse/boundary failures from semantic workflow problems in the adapter.
- [ ] Cover config extensions/nullability, literal inputs, required declarations, duplicate IDs, default and
  timeout edges, positive timeout/lookback rules, correlation key shape, title/body syntax, and Unicode.
- [ ] Use subset syntax warnings for Python unsupported EL; evaluate-error behavior belongs to execution.
  Keep malformed subset syntax severities aligned with the existing browser and Java applicable cases.
- [ ] Run topology/validation/config pytest files and all relevant shared case IDs. Once 16 exists, verify
  all three profiles through the central runner rather than relying solely on native assertions.

**Gate:** unsupported graph/config shapes fail before any executor side effects; no silent coercion.
Suggested commit: `feat: add Python workflow validation and parallel topology analysis`.

## Task 10: Implement SPI, value resolution, structured errors, and recovery policy

**Depends on:** 07, 08. **Deliverable:** side-effect boundaries independently testable before the driver.

**Files:** create `spi.py`, `errors.py`, `values.py`, `recovery.py`; associated four pytest files.

**Interfaces:**
- `NodeResult(status: NodeResultStatus | None, output: Mapping[str, object] | None)`.
- `NodeExecutionContext(workflow, instance, node, inputs)` owns its JSON data.
- `NodeExecutor.action_type() -> str`; `NodeExecutor.execute(context) -> NodeResult`.
- `ExecutorProvider.from_list(executors: Sequence[NodeExecutor]) -> ExecutorProvider`.
- `ExecutorProvider.get_executor(action_type: str) -> NodeExecutor | None`.
- `ErrorResolution(action: ErrorAction | None, targetNodeId: str | None = None)`.
- `WorkflowError(phase, nodeId, edgeId, expression, field, message, cause=None, original=None)`.
- `WorkflowErrorHandler.handle_error(instance, node, result, error) -> ErrorResolution`.
- `resolve_inputs(node, context)`, `recorded_inputs(node, context)`, `validate_result(node, result)`,
  `validate_outputs(node, output)`, `merge_output(instance, node, output)` live in `values.py`.
- `RecoveryPolicy.resolve(workflow, instance, node, result, error) -> Recovery`.

- [ ] Write registration tests for empty provider, snapshot isolation, null executors, blank types,
  duplicate types, and action-type method exceptions. Add result/handler malformed-boundary tests.
- [ ] Use permissive result/resolution construction where Java is permissive, then diagnose at engine
  boundaries. Do not replace recoverable malformed-result errors with constructor exceptions.
- [ ] Implement expression-valued string inputs and literal non-string inputs, preserving blank/null
  behavior. Capture field/expression on resolution errors. History's quiet resolution is distinct from
  execution input resolution and must not suppress execution failures.
- [ ] Validate required ACTION outputs before alias mapping. Non-action metadata behavior follows Java.
  Preserve undeclared outputs and explicit null. Add collision characterization if renamed keys collide;
  do not invent a cross-language order guarantee for Java HashMap ambiguity.
- [ ] Event output mappings all read the same original context; build a temporary result and publish only
  if all mappings succeed. No mappings produce an empty result, not the event payload.
- [ ] Implement phase-aware contextual wrapping and recovery decision validation. Invalid handlers fail
  once with `ERROR_HANDLER`, preserving original plus handler cause without recursive handler invocation.
- [ ] Keep `RecoveryPolicy` pure with respect to workflow state and callbacks. A returned `Recovery`
  exposes `awaits_external_delivery(node)` for the driver to apply in the correct phase.
- [ ] Run SPI/value/recovery-policy tests, mypy and ruff. Once adapter exists, run associated runtime TCK
  cases against both Java and Python, including malformed native values constructed by host scripts.

**Gate:** structured diagnostics preserve the phase and field; no partial output merge on failure.
Suggested commit: `feat: add Python executor and recovery extension contracts`.

## Task 11: Implement linear lifecycle, pending actions, and immutable history

**Depends on:** 09, 10. **Deliverable:** executable public API for validated non-parallel workflows.

**Files:** create `engine.py`, `driver.py`, `test_engine_linear.py`; update exports in `__init__.py`.

**Interfaces:** full lifecycle signatures use existing planned types:

```python
class WorkflowEngine:
    def __init__(
        self,
        executor_provider: ExecutorProvider | None = None,
        listeners: Sequence[WorkflowEventListener] | None = None,
        error_handler: WorkflowErrorHandler | None = None,
        *,
        clock: Callable[[], Instant] = system_instant,
    ) -> None:
        """Create a synchronous stateless engine with owned registrations."""

    def start_workflow(
        self, workflow: Workflow, initial_context: Mapping[str, object] | None = None,
        instance_id: str | None = None,
    ) -> WorkflowInstance:
        """Validate and advance a new instance to quiescence."""

    def complete_node(
        self, workflow: Workflow, instance: WorkflowInstance, node_id: str,
        result: NodeResult | None,
    ) -> WorkflowInstance:
        """Complete or repark the addressed active node and advance its branch."""

    def complete_current_node(
        self, workflow: Workflow, instance: WorkflowInstance, result: NodeResult | None,
    ) -> WorkflowInstance:
        """Complete the sole parked branch or reject an ambiguous completion."""

    def cancel_workflow(self, workflow: Workflow, instance: WorkflowInstance) -> WorkflowInstance:
        """Return a cancelled snapshot, or the existing terminal snapshot."""
```

These are interface declarations for implementation, not valid completed method bodies. `system_instant`
is implemented in `temporal.py` using `time.time_ns`; listener types are declared in `spi.py` in this task.

- [ ] Add red tests for start→end, start→pending ACTION→end, HUMAN_TASK parking, WAIT parking, invalid
  start inputs, cancellation, and completion of a terminal/wrong node.
- [ ] Define internal `WorkKind` CONTINUE/MOVE/ENTER/RETRY and immutable `BranchWork`; keep call-local
  deque and budget in `driver.py`. Establish the queue architecture now, even for one root branch.
- [ ] Implement validation and required start inputs before execution. Match Java's lack of start-default
  application; include an explicit browser-difference fixture instead of making Python more permissive.
- [ ] Invoke synchronous actions with resolved owned inputs. COMPLETED validates/maps/history-merges;
  PENDING parks and supports partial context output; FAILED enters the error policy.
- [ ] Build history with branch attribution, node/edge metadata, entered/completed timestamps, and recorded
  inputs. Complete the correct open visit in loops, never the first visit with the same node ID.
- [ ] Enforce 100 shared advancement units, terminal no-ops, and correct retained state on budget failure.
  Exact retry phase integration is completed in 13, with failing cases explicitly tracked until then.
- [ ] Define `WorkflowEventListener` no-op methods for started/completed/failed/cancelled, node entered/
  completed, and edge followed, with signatures matching corresponding Java event payloads. Implement
  basic ordered dispatch now; exhaustive ordering/isolation belongs to 13.
- [ ] Run linear engine tests, existing foundation tests, mypy and ruff. Activate initial Python adapter
  work in 16 so central lifecycle fixtures verify the driver as early as possible.

**Gate:** state is never stored on the engine; original instance/context/history remain unchanged.
Suggested commit: `feat: implement Python workflow lifecycle and pending execution`.

## Task 12: Complete structured fork/join and shared budget accounting

**Depends on:** 11. **Deliverable:** deterministic branch-aware runtime parity.

**Files:** modify `driver.py`, `engine.py`, and topology integration; create `test_engine_parallel.py`.
Add cases to `parallel.json` and `budgets.json` with the corpus owner.

**Interfaces:** preserve public lifecycle signatures. Internal driver accepts workflow/index/analysis,
instance, initial work deque, and host boundary callbacks; it returns a new instance at quiescence.

- [ ] Add nested fork, conditional paths, both completion orders, partial joins, looped forks, and mixed
  pending/synchronous action cases. Include repeated node visits and branch-attributed history.
- [ ] Port queue/move/enter/quiesce ordering from Java. Each child edge MOVE costs one unit; selecting a
  successful fork costs none. Preserve branch numbering in stable priority order.
- [ ] At a join, record incoming edge arrival and wait for required distinct arrivals; retain ordered
  arrivals across serialization. Nested joins must reconstruct parent branch identity exactly as Java.
- [ ] Ensure completing one parked node does not make unanswered siblings runnable. END and fail-fast
  failure terminate sibling work consistently with current Java retained-state semantics.
- [ ] Add 100/101-child and partial-budget cases that assert the exact entered prefix, context, history,
  branch IDs, and join arrivals. A budget failure must not fabricate an unentered child.
- [ ] Add convenience-completion rejection with multiple branches and explicit node completion success.
- [ ] Run all parallel/topology/budget Python tests and Java/Python shared cases. Run browser variants for
  pending-only and transformed-budget cases; verify Step and Run both preserve budget within advancement.

**Gate:** no hidden threads; exact branch state and failure prefixes match shared expectations.
Suggested commit: `feat: implement Python structured parallel execution`.

## Task 13: Complete recovery sequencing, retries, and listener guarantees

**Depends on:** 12. **Deliverable:** phase-specific recovery with exact callback and budget behavior.

**Files:** modify `driver.py`, `engine.py`, `recovery.py`, `spi.py`; create `test_engine_recovery.py`.

**Interfaces:** `WorkflowEventListener` signatures remain stable. `WorkflowError` chains retain both
handler cause and original diagnostic through explicit fields plus Python exception chaining.

- [ ] Run runtime recovery fixtures red against Python and implement one phase at a time.
- [ ] Local action execution retries permit eleven total attempts. External ACTION RETRY reexecutes;
  non-action external completion RETRY remains parked; event mapping retry remains parked.
- [ ] Edge-condition/edge-selection RETRY redoes routing only. Human input resolution retries on entry
  consume the shared driver budget. Recovery transition enqueues entry rather than recursive execution.
- [ ] Track last recovery diagnostic through budget exhaustion. Invalid handler responses fail once.
- [ ] Listener callbacks observe snapshots at the same points as Java: edge-followed before target entry
  or join accounting; node-completed after output/history update; pending/failed results omit completion.
- [ ] Add listener-throws-first, second-listener-still-runs, registration-list-mutation, retained-snapshot,
  and terminal-callback-state tests. Native Python tests verify `KeyboardInterrupt`/`SystemExit` propagate.
- [ ] Assert start-entry history timing separately from later entries. Recovery transition does not invent
  an edge-followed callback; cancellation observes terminal status before host persistence.
- [ ] Run runtime-host and runtime-recovery TCK profiles for Java/Python, plus all Python engine tests,
  mypy and ruff. Any changed Java expectation requires source evidence and review, not golden regeneration.

**Gate:** invocation counts, diagnostics, callbacks, and retained snapshots match the contract.
Suggested commit: `feat: complete Python recovery and lifecycle event semantics`.

## Task 14: Implement parked-node introspection and human-task presentation

**Depends on:** 11, 08. **Deliverable:** host-facing info APIs and faithful history presentation fields.

**Files:** create `info.py`, `test_info.py`; modify `engine.py`, `driver.py`, `values.py`, exports.

**Interfaces:** frozen `ActionInfo`, `HumanTaskInfo`, `ReceiveEventInfo`, `WaitInfo`, `OutputDefinition`,
`OutputOption`, and `EventOutputMapping`; all four engine `get_*_info` methods accept optional node_id.
`resolve_expression(expression: str | None, context: Mapping[str, object]) -> object` delegates to evaluator.

- [ ] Migrate info eligibility and output-definition metadata cases from Java before implementing getters.
- [ ] Resolve only active parked matching-kind nodes in WAITING instances. Convenience getters follow the
  single current node or first eligible parked branch when currentNodeId is null; do not pick arbitrarily.
- [ ] Action/human input resolution failures throw structured errors without recovery or state mutation.
  Match output labels, widget defaults, options, contextKey normalization, required flags, and defaults.
- [ ] Titles are EL expressions, not templates. Missing/blank/null/error uses node name; preserve lowercase
  boolean and agreed numeric formatting for scalar titles and correlation keys.
- [ ] Bodies are templates; parse failure falls back to description, expression failures render empty.
  Output is raw Markdown. Capture title/body at entry in history according to Java's configured-body rules.
  Python renders container values as compact JSON like the browser; Java's map/list text is an explicit
  presentation deviation, not a reason to change historical strings or weaken scalar assertions.
- [ ] Add cases where context changes after task entry, proving stored history is not recomputed while
  current info is resolved according to the existing API. Include looped tasks and multiple visits.
- [ ] Use precise temporal values in WaitInfo and ReceiveEventInfo; no scheduler is introduced.
- [ ] Run info/template/history TCK cases, native info tests, mypy and ruff.

**Gate:** getters are read-only and history records values from the correct visit.
Suggested commit: `feat: add Python parked-node info and human-task presentation`.

## Task 15: Implement event correlation, lookback, and timeout advancement

**Depends on:** 12, 14. **Deliverable:** full receive-event runtime host contract.

**Files:** create `events.py`, `test_events.py`; modify `engine.py`, `driver.py`, `info.py`.

**Interfaces:**
- `matches_event(workflow, instance, event, *, node_id=None) -> bool`.
- `evaluate_event_key(workflow, node_id, event) -> str | None`.
- `on_receive_event_timeout(workflow, instance, node_id) -> WorkflowInstance`.
- ReceiveEventInfo includes event type, match expressions, mappings, lookback, subscription key, timeout.

- [ ] Add event type mismatch, every-match predicate, null/error key, scalar key normalization, and
  event-only key scope cases. Missing/failed expressions return false/null according to the API.
- [ ] Match subscription key against context and event key against event with empty context; require equal
  non-null values before remaining predicates. Multi-branch convenience matching succeeds if any eligible
  receive branch matches. Matching never mutates state or delivers the event itself.
- [ ] Implement lookback `run-start`, `none`, and positive duration metadata. Do not query event storage.
- [ ] Normal completion excludes timeout edges; timeout completes history with empty output and follows
  the timeout edge without event mapping. It invokes actual node-completed and edge-followed callbacks.
- [ ] No-op when instance/node is ineligible; throw on an eligible receive node lacking a timeout edge.
  Preserve parked sibling branches and repeated-activation history. Do not claim activation-token safety.
- [ ] Run event/timeout TCK cases for Java/Python, validation cases for all three, native event tests,
  mypy and ruff. Add no real timer sleeps; host delivery is an explicit command.

**Gate:** event/timer race tests use serial host deliveries and preserve Java's current no-op semantics.
Suggested commit: `feat: add Python event correlation and receive-event timeouts`.

## Task 16: Complete the Python TCK adapter and verify all runtime profiles

**Depends on:** start after 11; finish after 12–15.
**Deliverable:** central verification of the actual Python API.

**Files:** create `python/tck_adapter/` files and `python/tests/test_tck_adapter.py`; update adapter config.

**Interfaces:** same describe/execute/export/import protocol as Java. Launch command is
`uv run --project . python -m tck_adapter` with working directory `python/`.

- [ ] Implement request parsing and session isolation independently of `flow_tck`; never import its
  assertions or the expected corpus into the adapter. Use production engine/model APIs exclusively.
- [ ] Port scripted-host behavior from the protocol, not Java engine behavior. Exhausted scripts remain
  harness errors even when caught by the Python runtime's normal exception boundary.
- [ ] Record native executor inputs, recovery calls, callbacks, and checkpoints. Normalize only documented
  wire/presentation differences; keep expression errors and non-finite observations typed.
- [ ] Expose exact required final capabilities in describe. During development the runner may use an
  explicit development profile, but release profile remains fixed and incomplete cases remain failures.
- [ ] Implement export/import with real `dump_instance`/`load_instance` and no expected-state reconstruction.
- [ ] Add process smoke tests for two consecutive independent runs, protocol error, malformed host result,
  unsupported expression, and nanosecond instance wire export.
- [ ] Run `uv run --project tools/tck python -m flow_tck run --adapter java --adapter python
  --adapter browser --report-dir .tck/m3` as one command line after adapters are built.
- [ ] Investigate every discrepancy. Classify genuine implementation bugs, confirmed pre-existing profile
  differences, or harness faults; do not add ad hoc per-case adapter exceptions.

**Gate:** all applicable runtime/expression/validation cases pass; adapter cannot inspect expectations.
Suggested commit: `test: verify Python engine with the shared compatibility kit`.

## Task 17: Add optional content-revision and change-set tools

**Depends on:** 07, 05. **Deliverable:** existing JSON document-tool contracts available in Python.

**Files:** create `document_tools/{__init__,revision,changesets}.py`, `test_document_tools.py`.
Modify `python/pyproject.toml`, lockfile, Python adapter, document-tools cases.

**Interfaces:**
- `content_revision(document: Mapping[str, JsonValue]) -> str`.
- `strip_layout(document: Mapping[str, JsonValue]) -> dict[str, JsonValue]`.
- `apply_changeset(document, change_set) -> ChangeSetResult`; both inputs are `Mapping[str, JsonValue]`.
- Frozen `ChangeSetResult`/`ChangeSetError` mirror current wire fields/error codes, not Python exceptions
  invented for normal change-set rejection.

- [ ] Add `rfc8785` to optional `document-tools` extra, resolve and lock it. Import it only within the
  document-tools package; core `import apitomy_flow` must work without the extra.
- [ ] Run all existing content hash vectors red, then implement deep-copy layout stripping and RFC 8785
  UTF-8 canonical hash with the existing `sha256:` prefix. Add non-ASCII key ordering and negative-zero
  vectors; characterize large-number constraints without silently narrowing legacy fixtures.
- [ ] Migrate every current change-set operation/error code from `ChangeSets.java` and shared vectors.
  Cover baseRevision conflict, atomic rollback, unset semantics, cascades, renames, ordering, and field
  validation. Hash the original raw document, not a codec-normalized workflow model.
- [ ] The legacy fixture token `@current` is resolved by the fixture migration layer as an explicit test
  input convention, never by the public change-set API. Calculate its value from the input document.
- [ ] Add mutation isolation tests proving failed and successful operations do not alter the input document.
- [ ] Run document-tools TCK across all three with the extra installed, native tool tests, mypy and ruff.
  Verify a clean core-only environment imports/runs a minimal workflow without the optional dependency.

**Gate:** hashes and change-set results match existing vectors exactly; no runtime core dependency added.
Suggested commit: `feat: add optional Python workflow document tools`.

## Task 18: Prove wire interchange, snapshot isolation, and host-boundary behavior

**Depends on:** 06, 13, 15, 16. **Deliverable:** bidirectional runtime resume and ownership evidence.

**Files:** create `tools/tck/src/flow_tck/interchange.py`, `tests/test_interchange.py`.
Expand serialization cases, Python snapshot tests, Java adapter tests; preserve Java ownership tests.

**Interfaces:** CLI `interchange --from java --to python --report-dir PATH` (and reverse/self pairs).
Cases declare export-prefix, continuation-program, continuation-host scripts, and final shared assertions.

- [ ] Test coordinator failure handling with fake producer/consumer adapters before real interchange.
- [ ] Produce a parked instance using the source engine; pass its raw wire unchanged to the destination
  codec; execute the continuation using real destination APIs. Assert intermediate and final state.
- [ ] Required scenarios: linear pending action; partial PENDING output; one of two parallel arrivals;
  nested join; receive-event mapping; timeout path; human task title/body/input; loop visit history;
  recovery after deserialization; cancellation/terminal no-op. Use portable expressions and JSON values.
- [ ] Run Java→Java and Python→Python controls as well as Java→Python/Python→Java to distinguish ordinary
  serialization defects from language interchange defects. Never run browser SimState as runtime wire.
- [ ] Assert existing timestamps retain nanoseconds through decoding/reencoding; newly created timestamps
  are valid and present, not equal across runtime clocks. Preserve branch IDs and ordered arrivals exactly.
- [ ] Add native ownership tests for executor input, callback retained snapshot, original completion payload,
  exported dictionaries, nested lists/nulls, and opaque immutable host values. Add a large-payload test
  checking structural sharing/copy count rather than a fragile millisecond threshold.
- [ ] Preserve Java weak-cache/concurrent-publication and exception-identity tests as native. Add Python
  tests for provider reuse across independent instances and absence of per-instance engine state.
- [ ] Run all four interchange directions, ownership tests, and TCK runtime profiles; confirm installed
  Python package codecs work, not just source-tree imports.

**Gate:** snapshots are transferable for the documented portable contract;
browser wire parity is not claimed.
Suggested commit: `test: prove Java Python instance interchange and snapshot isolation`.

## Task 19: Complete migration accounting and strengthen shared regression coverage

**Depends on:** 05, 06, 16, 17, 18. **Deliverable:** audited coverage with no silent semantic test loss.

**Files:** finish migration-map, deviations, all case files, inventory/report tooling and tests.
Update old Java/Vitest wrappers only where shared cases fully replace their assertions.

**Interfaces:** `flow_tck inventory --strict` exits nonzero on pending/unmapped/invalid dispositions.
`flow_tck compare REPORT...` checks corpus digest/profile completeness and shared observations where
expectations claim equivalence; it does not infer new equivalence for profile-specific outcomes.

- [ ] Walk every row in the migration matrix and every source-test inventory entry. Confirm the mapped
  case asserts the behavior, not merely that a similarly named case exists.
- [ ] Require at least 90% of reviewed eligible JSON-observable behaviors in shared data; explain every
  remainder. Report native-only counts and all-three versus runtime-pair sharing separately.
- [ ] Add deterministic generated topology/resume cases with a fixed seed and bounded small graphs.
  Materialize concrete JSON cases before adapter execution so all engines receive the same input. Store
  failing seeds and minimized cases; no random expected results or unreviewed goldens.
- [ ] Add metamorphic checks with explicit invariants: layout-only edits do not change content revision;
  dictionary key order does not change JSON equality; serializing between completions preserves results;
  priority ties retain declaration order; repeated Step versus Run agrees for browser-supported scenarios.
- [ ] Test harness sensitivity by mutating observation fields in a fake adapter: branch order, null/absent,
  output alias, callback count, retry count, extra visit, and error phase must all produce failures.
- [ ] Review deviations for overly broad scopes. Every deviation identifies cases and a reason; no
  wildcard exemption for all Python failures or all browser history.
- [ ] Remove redundant old semantic wrappers only after strict coverage passes; retain native tests named
  in the matrix. Update contributor guidance: new engine behavior needs a TCK case plus native-only tests
  where language mechanisms require them.
- [ ] Run full Java suite, full UI suite/typecheck, full Python suite/mypy/ruff, strict TCK, and interchange.

**Gate:** no pending/unmapped semantic behavior; no required xfail;
the independent comparator catches seeded faults.
Suggested commit: `test: complete cross-runtime semantic test migration`.

## Task 20: Integrate CI, distribution testing, documentation, and release gates

**Depends on:** 19.
**Deliverable:** independently installable Python distribution with reproducible verification.

**Files:**
- Modify `.github/workflows/verify.yaml`, `build.sh`, `README.md`, `CONTRIBUTING.md`, `CLAUDE.md`.
- Create `python/tests/test_installed_package.py`, `python/examples/pending_approval.py`.
- Create `docs/user-guide/python-engine.md`, `docs/developer-guide/conformance-tck.md`.
- Modify installation/building/architecture/current-contracts docs and `mkdocs.yml` navigation.
- Create `.github/workflows/python-publish.yaml` only with reviewed release policy and authentication setup.

**Interfaces:** existing workflows retain current gates. New CI executes standalone tooling tests,
Python version matrix, TCK profiles, cross-runtime resume, and installed-package smoke tests.

- [ ] Add Python 3.12/3.14 jobs running locked dependency sync, pytest, ruff, mypy, and distribution build.
  Choose released setup actions and pin actual commit SHAs, matching repository style; do not fabricate SHAs.
- [ ] Add a cross-runtime TCK job provisioning existing Java/Node versions plus Python. Build adapters,
  run profiles and interchange, upload JSON/JUnit reports on success and failure. Require matching corpus
  digests before comparing results from different jobs. Make schema/inventory checks a required gate.
- [ ] Keep existing Java/UI/browser jobs. Browser adapter runs pure simulator code in Node; existing
  Playwright contracts remain necessary for actual browser integration, rendering, and packaged consumers.
- [ ] Build wheel and sdist with `uv build --project python`; install the wheel into a clean environment
  outside the source tree and execute the example plus a JSON round-trip/resume smoke test. Build/install
  from sdist separately to detect missing files. Assert `py.typed` and license metadata are packaged.
- [ ] Installed-package tests assert the imported module path is inside the clean environment, not the
  repository checkout. Core-only installation must not require rfc8785, test adapters, Java, or Node.
- [ ] Document Python executor registration, start/complete/persist loop, branch-addressed completion,
  event correlation/timeouts/lookback, synchronous versus external async work, and error/listener policies.
- [ ] Document the portable EL dialect including `+=`, unsupported syntax, numeric boundaries, browser
  differences, and the precise scope of Java/Python instance interchange.
- [ ] Document adding a TCK case, capabilities/deviations, adapter development, inventory rules, and report
  interpretation. Add an executable Python example referenced from docs; verify the example in CI.
- [ ] Integrate Python/TCK into root developer commands without requiring publishing credentials. Python
  publish workflow uses a dry-run/artifact build until package name ownership, trusted publishing, release
  version mapping, and tag policy are configured by the maintainer. Actual publication is a separate action.
- [ ] Run the final verification matrix below and record actual output in the handoff completion report.

**Gate:** wheel and sdist work independently; all required profiles and existing CI checks pass.
Suggested commit: `build: verify and package the Python Flow engine with shared TCK gates`.

## 2. Final verification matrix

Run these from the specified directory. Bootstrap/install dependencies before verification; commands assume
all tasks have been implemented. Do not claim these commands exist in the current repository before then.

| Working directory | Command | Required evidence |
| --- | --- | --- |
| `engine/` | `./mvnw -B clean verify` | Existing and new Java tests pass |
| `ui/` | `npm ci` | Locked dependency installation |
| `ui/` | `npm test` | Existing and adapter Vitest suites pass |
| `ui/` | `npx tsc --noEmit` | Existing project typecheck passes |
| `ui/` | `npx tsc -p tsconfig.tck.json --noEmit` | Adapter typecheck passes |
| `ui/` | `npm run lint` | Existing and adapter lint passes |
| `ui/` | `npm run build` | Published UI library still builds |
| `ui/` | `npm run build:tck` | Node adapter bundle built |
| `ui/` | `npm run test:browser` | Browser and packed consumer contracts pass |
| repository root | `uv sync --project python --locked --extra document-tools` | Python environment reproducible |
| repository root | `uv run --project python pytest python/tests` | Python native tests pass |
| repository root | `uv run --project python mypy python/src python/tck_adapter` | Python typing passes |
| repository root | `uv run --project python ruff check python` | Python lint passes |
| repository root | `uv run --project tools/tck pytest tools/tck/tests` | Independent harness verified |
| repository root | `uv run --project tools/tck python -m flow_tck validate` | Corpus/schema/profile integrity |
| repository root | `uv run --project tools/tck python -m flow_tck inventory --strict` | Complete migration accounting |
| repository root | `uv run --project tools/tck python -m flow_tck run --adapter java --adapter python --adapter browser --strict --report-dir .tck/final` | All applicable cases pass |
| repository root | `uv run --project tools/tck python -m flow_tck interchange --from java --to python --report-dir .tck/jp` | Java snapshots resume in Python |
| repository root | `uv run --project tools/tck python -m flow_tck interchange --from python --to java --report-dir .tck/pj` | Python snapshots resume in Java |
| repository root | `uv run --project tools/tck python -m flow_tck interchange --from java --to java --report-dir .tck/jj` | Java serialization control |
| repository root | `uv run --project tools/tck python -m flow_tck interchange --from python --to python --report-dir .tck/pp` | Python serialization control |
| repository root | `uv build --project python` | Wheel and sdist built |
| clean temporary directory | installed-package smoke tests from task 20 | Neither source tree nor optional extra masks packaging errors |

## 3. Definition of done

- [ ] Native Python runtime supports every in-scope Java execution capability with the initial subset EL.
- [ ] Browser simulator remains compatible with its existing APIs and intentional semantics.
- [ ] TCK comparison is centralized; adapters execute inputs and cannot inspect expected results.
- [ ] Every required capability case passes and every not-applicable case has an explicit profile reason.
- [ ] Every existing semantic test has a reviewed disposition; shared coverage meets the design's target.
- [ ] Cross-runtime resume passes both directions for the portable contract, including nanosecond wire data.
- [ ] Runtime core installs without third-party dependencies; document tools work with the optional extra.
- [ ] Native ownership, cache/concurrency, exception-boundary, and real-browser tests remain in place.
- [ ] Full verification matrix passes with reports tied to code revision and corpus digest.
- [ ] Documentation and executable examples explain limits accurately; no full Jakarta EL parity claim.

## 4. Copyable handoff prompt

```text
Implement the Python Flow engine and shared TCK in this repository.

Read these documents first:
1. docs/superpowers/specs/2026-12-14-python-engine-tck-design.md
2. docs/superpowers/plans/2026-12-14-python-engine-tck.md
3. docs/superpowers/plans/2026-12-14-python-engine-tck-migration.md

The inspected baseline is 249d646e95cc9b75debbcdabcb03f895c9482537. Inspect intervening
changes and repository instructions before editing. Follow the task dependency graph.
Python initially implements the browser-supported EL dialect, including concatenation.
Do not expand the browser into a production runtime or replace Java's Jakarta EL.

Use shared expected cases and the independent TCK runner as the behavioral contract.
Retain native tests for language-specific mechanisms. No silent skips, weakened assertions,
unreviewed generated goldens, or adapter implementations of engine algorithms.

Implement one reviewable task at a time, keeping task checkboxes and migration accounting
current. Provide the per-task completion report and actual verification evidence.
If using multiple agents, assign exclusive file ownership according to the plan and keep
one coordinator responsible for contract changes and integration.

Do not publish artifacts or push changes without explicit authorization. Stop and report
genuine specification contradictions with source evidence and a minimal reproducer.
```
