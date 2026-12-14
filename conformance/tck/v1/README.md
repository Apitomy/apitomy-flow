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
  Each op accepts only its own fields.
- `assertions`: base assertions that apply to every applicable profile. Operators are `equals`,
  `containsFields`, `absent`, `present`, `matchesPattern` and `length`; paths are JSON Pointers into the
  observation of the command named by `at`.
- `variants`: optional profile-specific additions. Each has `profiles`, a `deviationId` from
  `deviations.json`, and `assertions`. Variants only add assertions. Two effective assertions on the same
  command/path must be identical, so alternative outcomes live entirely in variants, never in base entries.

Control objects are closed (`additionalProperties: false`); a misspelled or misplaced field fails loading.
Workflow, context, event, result output, document and change-set payloads stay open JSON so host extensions
are never closed off by this schema.

## Validation rules beyond JSON Schema

`flow_tck.corpus.load_corpus` additionally rejects duplicate case IDs, duplicate command IDs within a case,
unknown capabilities, unknown or uncovered deviations, unknown or inapplicable variant profiles, assertions
on unknown commands, conflicting overlapping assertions, applicable profiles with no expectations, case files
missing from the manifest, manifest entries without files, and manifest case IDs that disagree with files.

The corpus digest is SHA-256 over the relative path and canonical JSON bytes (sorted keys, compact
separators, UTF-8) of the manifest, every referenced case file, both schemas, profiles and deviations.
Formatting changes do not alter the digest; any content change does. The migration map is not part of the
digest.

## Migration map

Each record has `sourceId`, `sourceFile`, `sourceSymbol`, `category`, `behaviorIds`, `caseIds` and
`disposition` (`shared`, `native` or temporary `pending`). `native` needs a `reason`; `shared` needs case IDs.
Generated tests (parameterized rows, dynamic factories, loop-generated or template-literal titles) are one
`family` record naming their fixture source and fixture IDs; nothing claims that generated rows were
enumerated from a regular expression. `pending` is allowed during migration and forbidden at acceptance.

Regenerate inventory drafts and validate with:

```bash
uv run --project tools/tck pytest tools/tck/tests
```
