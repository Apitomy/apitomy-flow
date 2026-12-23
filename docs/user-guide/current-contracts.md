# Current contracts and compatibility

These guides describe the source on `main`. A change reaches users in the next release; the
[releases](https://github.com/Apitomy/apitomy-flow/releases) list what each published version contains.
Historical audits and design plans describe their own revisions and are not current API specifications.

## Three independent versions

1. **Artifact version:** select a compatible engine/UI release, or build `main` locally. Java, Python and
   the UI share one version number per release. A snapshot or `.dev0` version in `pom.xml`, `package.json` or
   `pyproject.toml` does not prove a change is published.
2. **Wire schema version:** [typed configuration v1](typed-configuration.md) defines structural JSON
   compatibility. Compatible additions retain v1; incompatible changes need a new schema and migration.
3. **Workflow revision:** `Workflow.version` is host-managed metadata. Instances store `workflowId`, not
   a pinned definition version. Hosts must retain and resume against the original compatible definition.
   Automatic pinning/resume compatibility is proposed in [#116](https://github.com/Apitomy/apitomy-flow/issues/116).

The Java model preserves record shapes while adding typed config adapters; TypeScript now narrows configs
by node kind and uses `unknown` for runtime payloads. Follow the
[source migration steps](typed-configuration.md#source-compatibility-and-migration). Optional/null positions
are supported. Round trips preserve supported data, not whitespace, property order, or omitted/null outer
fields. Configuration extensions belong in namespaced JSON keys.

## Responsibilities at integration boundaries

| Boundary | Current behavior | Host responsibility / proposed follow-up |
|---|---|---|
| Persistence | Engine returns JSON snapshots; callbacks are synchronous observations | Persist atomically and dispatch durable work through host transactions/outboxes |
| Completion | `completeNode` addresses an active parked node by ID | Serialize deliveries and deduplicate; activation identity is proposed in [#115](https://github.com/Apitomy/apitomy-flow/issues/115) |
| Parallel context | Outputs merge into shared context; later writes can overwrite keys | Choose distinct aliases; collision policy is proposed in [#120](https://github.com/Apitomy/apitomy-flow/issues/120) |
| Timers/retries | Waits park; call-local retry/transition guards bound recovery | Schedule wake-ups/backoff; see [#85](https://github.com/Apitomy/apitomy-flow/issues/85) and [#86](https://github.com/Apitomy/apitomy-flow/issues/86) |
| Validation | Definition shape/semantics and required action output presence are checked | Validate human submissions and domain values; reusable runtime validation is proposed in [#117](https://github.com/Apitomy/apitomy-flow/issues/117) |
| Editor synchronization | Mount-initialized graph, live metadata, transactional local history | Remount with a key for replacement; further synchronization is proposed in [#121](https://github.com/Apitomy/apitomy-flow/issues/121) |
| Simulation | Shared fixtures verify a browser EL/routing subset | Verify real executors, timers and correlation with the engine you run |
| Python engine | Runtime parity with Java, including the EL subset; Java/Python instance interchange checked by the TCK | Compute values that need other syntax in an action or host code |

## Python engine and shared TCK

The [Python engine](python-engine.md) (`apitomy-flow`, Python 3.12+) implements the Java runtime contract,
including the EL subset that Java, Python and the browser share. Runtime behavior of all three implementations is pinned
by the shared [conformance TCK](../developer-guide/conformance-tck.md); profile-specific differences are
listed in `conformance/tck/v1/deviations.json`. The Python distribution is published to PyPI as `apitomy-flow`
from 4.0.1 on, under the same version number and release tag as the Java and npm artifacts.

## Migration checks

- Replace mutation of Java context/config/history collections with construction of new values. Nested JSON
  is owned by snapshots; opaque Java objects are still host-owned immutable references.
- Add explicit `outputs` to receive-event nodes whose event payload is read downstream; a node without
  outputs no longer flat-merges the event into context (see
  [Migrating from the flat merge](event-correlation.md#migrating-from-the-flat-merge)).
- Enumerate `activeBranches` and use node-addressed completion/info methods when parallel work is possible.
  `currentNodeId` alone cannot identify multiple parked branches.
- Remove duplicate executor registrations and malformed extension results; inspect structured
  [engine errors](../developer-guide/engine-errors.md) instead of parsing `failureReason` strings.
- **Breaking for Java hosts:** rewrite expressions that use Jakarta EL syntax outside the shared subset, or read
  properties of Java objects. The Java engine now rejects them, as Python and the browser do, and
  `UNSUPPORTED_EXPRESSION_DIALECT` means that the expression fails in every engine. See
  [migrating Java definitions](workflow-model.md#migrating-java-definitions-that-use-other-el-syntax).
- Keep host definition and instance revisions consistent when rendering and resuming. The viewer does not
  repair an instance against an edited definition.
- Run [executable examples and browser checks](../developer-guide/documentation-checks.md) against the
  artifacts/source you intend to deploy.
