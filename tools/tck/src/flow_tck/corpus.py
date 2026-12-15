"""Load and validate the versioned TCK corpus.

The corpus root is the directory containing ``manifest.json`` (for example ``conformance/tck/v1``). Loading
validates every contract file against ``case.schema.json`` and then applies the semantic rules that JSON
Schema cannot express: unique IDs, known capabilities/profiles/deviations, manifest completeness,
per-profile expectations, and non-conflicting assertions.
"""

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

CASE_SCHEMA_FILE: str = "case.schema.json"
PROTOCOL_SCHEMA_FILE: str = "protocol.schema.json"
MANIFEST_FILE: str = "manifest.json"
PROFILES_FILE: str = "profiles.json"
DEVIATIONS_FILE: str = "deviations.json"
MIGRATION_MAP_FILE: str = "migration-map.json"
CASES_DIRECTORY: str = "cases"
REQUIRED_STATUS: str = "required"

_LIFECYCLE_CAPABILITIES: frozenset[str] = frozenset([
    "routing-pending-v1", "parallel-v1", "simulation-step-v1", "runtime-host-v1", "runtime-recovery-v1",
    "runtime-events-v1", "runtime-wire-v1"])

#: Design section 5.3: a command is valid in a case only when the case requires at least one of these
#: capabilities, so an adapter is never asked to synthesize a result for a capability it does not implement.
COMMAND_CAPABILITIES: dict[str, frozenset[str]] = {
    "expression": frozenset(["expression-common-v1", "expression-subset-v1", "expression-jakarta-v1"]),
    "template": frozenset(["template-v1"]),
    "validate": frozenset(["validation-v1"]),
    "definitionRoundTrip": frozenset(["definition-v1"]),
    "topology": frozenset(["parallel-v1", "validation-v1"]),
    "start": _LIFECYCLE_CAPABILITIES,
    "complete": _LIFECYCLE_CAPABILITIES,
    "cancel": _LIFECYCLE_CAPABILITIES,
    "timeout": frozenset(["runtime-events-v1"]),
    "matchesEvent": frozenset(["runtime-events-v1"]),
    "eventKey": frozenset(["runtime-events-v1"]),
    "info": frozenset(["routing-pending-v1", "runtime-host-v1", "runtime-events-v1"]),
    # Persisting and resuming a parked instance is part of routing; runtime adapters round-trip the wire form,
    # the browser round-trips its SimState.
    "roundTrip": frozenset(["runtime-wire-v1", "routing-pending-v1"]),
    "step": frozenset(["simulation-step-v1"]),
    "run": frozenset(["simulation-step-v1"]),
    "revision": frozenset(["document-tools-v1"]),
    "applyChanges": frozenset(["document-tools-v1"]),
}

#: Host script sections and the capability each one needs (only runtime adapters install hosts).
HOST_CAPABILITIES: dict[str, str] = {
    "executors": "runtime-host-v1",
    "provider": "runtime-host-v1",
    "listeners": "runtime-host-v1",
    "recovery": "runtime-recovery-v1",
}


class CorpusError(Exception):
    """Raised when the corpus violates its contract; ``problems`` lists every violation found."""

    def __init__(self, problems: list[str]) -> None:
        """Create the error from a non-empty list of human-readable problems."""
        super().__init__("invalid TCK corpus:\n  " + "\n  ".join(problems))
        self.problems: list[str] = problems


@dataclass(frozen=True)
class Corpus:
    """A validated, immutable view of the TCK corpus."""

    root: Path
    manifest: dict[str, Any]
    cases: tuple[dict[str, Any], ...]
    profiles: dict[str, Any]
    deviations: dict[str, Any]
    migration_map: dict[str, Any]
    digest: str

    def case_ids(self) -> set[str]:
        """Return every case ID in the corpus."""
        return {case["id"] for case in self.cases}

    def applicable_profiles(self, case: Mapping[str, Any]) -> list[str]:
        """Return the profile IDs for which every capability the case requires has status ``required``."""
        return _applicable_profiles(self.profiles, case)


def canonical_bytes(data: Any) -> bytes:
    """Return deterministic bytes for parsed JSON, independent of file formatting and key order."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def compute_digest(documents: Mapping[str, Any]) -> str:
    """Return a SHA-256 digest over relative paths and canonical bytes of the given parsed documents."""
    hasher = hashlib.sha256()
    for relativePath in sorted(documents):
        hasher.update(relativePath.encode("utf-8") + b"\0")
        hasher.update(canonical_bytes(documents[relativePath]) + b"\0")
    return hasher.hexdigest()


def _applicable_profiles(profiles: Mapping[str, Any], case: Mapping[str, Any]) -> list[str]:
    """Return profiles in which every required capability of ``case`` has status ``required``."""
    result: list[str] = []
    for profileId, profile in profiles.get("profiles", {}).items():
        capabilities = profile.get("capabilities", {})
        if all(capabilities.get(capability, {}).get("status") == REQUIRED_STATUS
               for capability in case.get("requires", [])):
            result.append(profileId)
    return result


def load_corpus(root: Path) -> Corpus:
    """Load, schema-validate and semantically validate the corpus rooted at ``root``.

    Raises ``CorpusError`` listing every problem when the corpus is invalid.
    """
    problems: list[str] = []
    documents: dict[str, Any] = {}

    def read(relativePath: str) -> Any:
        try:
            data = json.loads((root / relativePath).read_text(encoding="utf-8"))
        except FileNotFoundError:
            problems.append(f"{relativePath}: file not found")
            return None
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            problems.append(f"{relativePath}: unreadable JSON: {error}")
            return None
        documents[relativePath] = data
        return data

    caseSchema = read(CASE_SCHEMA_FILE)
    protocolSchema = read(PROTOCOL_SCHEMA_FILE)
    if not isinstance(caseSchema, dict) or not isinstance(protocolSchema, dict):
        raise CorpusError(problems or ["schemas must be JSON objects"])
    for name, schema in ((CASE_SCHEMA_FILE, caseSchema), (PROTOCOL_SCHEMA_FILE, protocolSchema)):
        for error in Draft202012Validator(Draft202012Validator.META_SCHEMA).iter_errors(schema):
            problems.append(f"{name}: invalid schema: {error.message}")
    if problems:
        raise CorpusError(problems)
    registry = _build_registry(caseSchema, protocolSchema)
    caseSchemaId: str = caseSchema["$id"]

    def check(relativePath: str, data: Any, definition: str) -> bool:
        validator = Draft202012Validator({"$ref": f"{caseSchemaId}#/$defs/{definition}"}, registry=registry)
        errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
        for error in errors:
            location = "/".join(str(part) for part in error.absolute_path)
            problems.append(f"{relativePath}: /{location}: {error.message}")
        return not errors

    manifest = read(MANIFEST_FILE)
    profiles = read(PROFILES_FILE)
    deviations = read(DEVIATIONS_FILE)
    migrationMap = json.loads((root / MIGRATION_MAP_FILE).read_text(encoding="utf-8")) \
        if (root / MIGRATION_MAP_FILE).exists() else None
    manifestOk = check(MANIFEST_FILE, manifest, "manifest")
    profilesOk = check(PROFILES_FILE, profiles, "profiles")
    deviationsOk = check(DEVIATIONS_FILE, deviations, "deviations")
    if migrationMap is None:
        problems.append(f"{MIGRATION_MAP_FILE}: file not found")
    else:
        check(MIGRATION_MAP_FILE, migrationMap, "migrationMap")
    if not (manifestOk and profilesOk and deviationsOk):
        raise CorpusError(problems)

    problems.extend(_check_profiles(profiles))
    profileIds = set(profiles["profiles"])
    capabilityIds = set(profiles["capabilities"])
    deviationProfiles = {d["id"]: set(d["profiles"]) for d in deviations["deviations"]}

    cases: list[dict[str, Any]] = []
    listed: set[str] = set()
    for entry in manifest["caseFiles"]:
        relativePath = entry["path"]
        if relativePath in listed:
            problems.append(f"{MANIFEST_FILE}: case file {relativePath} listed more than once")
            continue
        listed.add(relativePath)
        data = read(relativePath)
        if data is None or not check(relativePath, data, "caseFile"):
            continue
        fileIds = [case["id"] for case in data["cases"]]
        if fileIds != entry["caseIds"]:
            problems.append(f"{MANIFEST_FILE}: caseIds for {relativePath} {entry['caseIds']} do not match "
                            f"the file's case IDs {fileIds}")
        cases.extend(data["cases"])
    casesDirectory = root / CASES_DIRECTORY
    if casesDirectory.is_dir():
        for path in sorted(casesDirectory.rglob("*")):
            relativePath = path.relative_to(root).as_posix()
            if path.is_file() and relativePath not in listed:
                problems.append(f"{relativePath}: case file is not listed in {MANIFEST_FILE}")

    seenCaseIds: set[str] = set()
    for case in cases:
        if case["id"] in seenCaseIds:
            problems.append(f"duplicate case id '{case['id']}'")
        seenCaseIds.add(case["id"])
        problems.extend(_check_case(case, profiles, capabilityIds, profileIds, deviationProfiles))
    problems.extend(_check_deviations(deviations, profileIds, seenCaseIds))

    if problems:
        raise CorpusError(problems)
    return Corpus(root=root, manifest=manifest, cases=tuple(cases), profiles=profiles, deviations=deviations,
                  migration_map=migrationMap or {}, digest=compute_digest(documents))


def _build_registry(caseSchema: dict[str, Any], protocolSchema: dict[str, Any]) -> Registry:
    """Register both schemas by ``$id`` so cross-file references resolve."""
    return Registry().with_resources([
        (caseSchema["$id"], Resource.from_contents(caseSchema)),
        (protocolSchema["$id"], Resource.from_contents(protocolSchema)),
    ])


def _check_profiles(profiles: Mapping[str, Any]) -> list[str]:
    """Every profile must declare a status for exactly the declared capabilities."""
    problems: list[str] = []
    capabilityIds = set(profiles["capabilities"])
    for profileId, profile in profiles["profiles"].items():
        declared = set(profile["capabilities"])
        for missing in sorted(capabilityIds - declared):
            problems.append(f"{PROFILES_FILE}: profile '{profileId}' has no status for capability '{missing}'")
        for unknown in sorted(declared - capabilityIds):
            problems.append(f"{PROFILES_FILE}: profile '{profileId}' declares unknown capability '{unknown}'")
    return problems


def _check_deviations(deviations: Mapping[str, Any], profileIds: set[str], caseIds: set[str]) -> list[str]:
    """Deviation IDs are unique and reference known profiles and cases."""
    problems: list[str] = []
    seen: set[str] = set()
    for deviation in deviations["deviations"]:
        deviationId = deviation["id"]
        if deviationId in seen:
            problems.append(f"{DEVIATIONS_FILE}: duplicate deviation id '{deviationId}'")
        seen.add(deviationId)
        for profileId in deviation["profiles"]:
            if profileId not in profileIds:
                problems.append(f"{DEVIATIONS_FILE}: deviation '{deviationId}' references unknown profile "
                                f"'{profileId}'")
        for caseId in deviation["caseIds"]:
            if caseId not in caseIds:
                problems.append(f"{DEVIATIONS_FILE}: deviation '{deviationId}' references unknown case '{caseId}'")
    return problems


def _check_case(case: Mapping[str, Any], profiles: Mapping[str, Any], capabilityIds: set[str],
              profileIds: set[str], deviationProfiles: Mapping[str, set[str]]) -> list[str]:
    """Apply the semantic rules for one schema-valid case."""
    caseId: str = case["id"]
    problems: list[str] = []

    commandIds: set[str] = set()
    for command in case["program"]:
        if command["id"] in commandIds:
            problems.append(f"case '{caseId}': duplicate command id '{command['id']}'")
        commandIds.add(command["id"])

    requires = set(case["requires"])
    for command in case["program"]:
        allowed = COMMAND_CAPABILITIES.get(command["op"], frozenset())
        if not requires & allowed:
            problems.append(f"case '{caseId}': command '{command['id']}' ({command['op']}) needs one of "
                            f"{sorted(allowed)} in requires")
        if command.get("executionMode") == "step" and "simulation-step-v1" not in requires:
            problems.append(f"case '{caseId}': command '{command['id']}' executionMode 'step' needs "
                            f"simulation-step-v1 in requires")
    for section in case.get("host", {}):
        if HOST_CAPABILITIES[section] not in requires:
            problems.append(f"case '{caseId}': host '{section}' needs {HOST_CAPABILITIES[section]} in requires")

    for capability in case["requires"]:
        if capability not in capabilityIds:
            problems.append(f"case '{caseId}': unknown capability '{capability}'")

    variants: list[dict[str, Any]] = case.get("variants", [])
    allAssertions = list(case["assertions"]) + [a for v in variants for a in v["assertions"]]
    for assertion in allAssertions:
        if assertion["at"] not in commandIds:
            problems.append(f"case '{caseId}': assertion targets unknown command '{assertion['at']}'")

    applicable = _applicable_profiles(profiles, case)
    for variant in variants:
        deviationId = variant["deviationId"]
        if deviationId not in deviationProfiles:
            problems.append(f"case '{caseId}': unknown deviation '{deviationId}'")
        for profileId in variant["profiles"]:
            if profileId not in profileIds:
                problems.append(f"case '{caseId}': variant references unknown profile '{profileId}'")
            elif profileId not in applicable:
                problems.append(f"case '{caseId}': variant profile '{profileId}' is not applicable to this case")
            elif deviationId in deviationProfiles and profileId not in deviationProfiles[deviationId]:
                problems.append(f"case '{caseId}': deviation '{deviationId}' does not cover profile '{profileId}'")

    problems.extend(_conflicts(caseId, "base", case["assertions"]))
    if "interchange" in case:
        problems.extend(_check_interchange(caseId, case["interchange"], requires))
    for profileId in applicable:
        effective = list(case["assertions"]) + [
            a for v in variants if profileId in v["profiles"] for a in v["assertions"]]
        if not effective:
            problems.append(f"case '{caseId}': no expectations for applicable profile '{profileId}'")
        problems.extend(_conflicts(caseId, profileId, effective))
    return problems


def _check_interchange(caseId: str, interchange: Mapping[str, Any], requires: set[str]) -> list[str]:
    """Apply the semantic rules for a case's interchange continuation."""
    problems: list[str] = []
    if "runtime-wire-v1" not in requires:
        problems.append(f"case '{caseId}': interchange needs runtime-wire-v1 in requires")
    commandIds: set[str] = set()
    for command in interchange["program"]:
        if command["id"] in commandIds:
            problems.append(f"case '{caseId}': duplicate interchange command id '{command['id']}'")
        commandIds.add(command["id"])
        if not requires & COMMAND_CAPABILITIES.get(command["op"], frozenset()):
            problems.append(f"case '{caseId}': interchange command '{command['id']}' ({command['op']}) is not "
                            f"covered by requires")
    for section in interchange.get("host", {}):
        if HOST_CAPABILITIES[section] not in requires:
            problems.append(f"case '{caseId}': interchange host '{section}' needs {HOST_CAPABILITIES[section]} "
                            f"in requires")
    for assertion in interchange["assertions"]:
        if assertion["at"] not in commandIds:
            problems.append(f"case '{caseId}': interchange assertion targets unknown command '{assertion['at']}'")
    problems.extend(_conflicts(caseId, "interchange", interchange["assertions"]))
    return problems


def _conflicts(caseId: str, scope: str, assertions: Iterable[Mapping[str, Any]]) -> list[str]:
    """Report assertions on the same command/path that are not identical."""
    byTarget: dict[tuple[str, str], set[bytes]] = {}
    for assertion in assertions:
        byTarget.setdefault((assertion["at"], assertion["path"]), set()).add(canonical_bytes(assertion))
    return [f"case '{caseId}': conflicting assertions for {scope} on command '{at}' path '{path}'"
            for (at, path), variants in sorted(byTarget.items()) if len(variants) > 1]
