"""Tests for native test inventory scanning and migration-map validation."""

import copy
from pathlib import Path
from typing import Any

from flow_tck.corpus import load_corpus
from flow_tck.inventory import (
    SourceTest,
    draft_migration_records,
    family_row_ids,
    inventory_sources,
    validate_inventory,
)

REPO_ROOT: Path = Path(__file__).resolve().parents[3]
CORPUS_ROOT: Path = REPO_ROOT / "conformance" / "tck" / "v1"


def writeFile(root: Path, relative: str, text: str) -> None:
    """Write a source file below a scratch repository root."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


JAVA_SOURCE = """package io.apitomy.flow.engine;

class SampleTest {
    @Test
    void plainTest() {}

    @ParameterizedTest(name = "row: {0}")
    @ValueSource(strings = {"a", "b"})
    void parameterized(String value) {}

    @TestFactory
    Stream<DynamicTest> generated() { return Stream.empty(); }

    void helperIsNotATest() {}

    @Test
    public void publicTest() throws Exception {}
}
"""

TS_SOURCE = """import { describe, it } from 'vitest';
import fixtures from '../../../conformance/routing.json';

describe('outer', () => {
    it('static title', () => {});
    describe("inner", () => {
        test("nested \\"quoted\\" title", () => {});
    });
    it.each([
        ['a', 1],
        ['b', 2],
    ])('each %s row', (name, value) => {});
    for (const fixture of fixtures) {
        it(`${fixture.name}: evaluation`, () => {});
        it(fixture.name, () => {});
    }
    it(`plain template`, () => {});
});

it('top level', () => {});
"""


def scratchRepo(tmpPath: Path) -> Path:
    """Create a scratch repository with one Java and one Vitest source."""
    writeFile(tmpPath, "engine-java/src/test/java/io/apitomy/flow/engine/SampleTest.java", JAVA_SOURCE)
    writeFile(tmpPath, "ui/src/simulation/sample.test.ts", TS_SOURCE)
    writeFile(tmpPath, "ui/src/simulation/notATest.ts", "it('ignored', () => {});\n")
    return tmpPath


def byId(sources: list[SourceTest]) -> dict[str, SourceTest]:
    """Index sources by their stable identifier."""
    return {source.sourceId: source for source in sources}


def test_java_methods_are_inventoried_with_categories(tmp_path: Path) -> None:
    sources = byId(inventory_sources(scratchRepo(tmp_path)))
    prefix = "engine-java/src/test/java/io/apitomy/flow/engine/SampleTest.java#SampleTest."
    assert sources[prefix + "plainTest"].category == "test"
    assert sources[prefix + "publicTest"].category == "test"
    assert sources[prefix + "parameterized"].category == "parameterized-family"
    assert sources[prefix + "generated"].category == "dynamic-family"
    assert prefix + "helperIsNotATest" not in sources
    assert sources[prefix + "plainTest"].language == "java"
    assert sources[prefix + "plainTest"].file == "engine-java/src/test/java/io/apitomy/flow/engine/SampleTest.java"
    assert sources[prefix + "plainTest"].symbol == "SampleTest.plainTest"


def test_vitest_titles_are_inventoried_with_describe_paths(tmp_path: Path) -> None:
    sources = inventory_sources(scratchRepo(tmp_path))
    vitest = [(s.symbol, s.category) for s in sources if s.language == "vitest"]
    assert vitest == [
        ("outer > static title", "test"),
        ('outer > inner > nested "quoted" title', "test"),
        ("outer > each %s row", "parameterized-family"),
        ("outer > ${fixture.name}: evaluation", "dynamic-family"),
        ("outer > <expr:fixture.name>", "dynamic-family"),
        ("outer > plain template", "test"),
        ("top level", "test"),
    ]
    assert all(s.file == "ui/src/simulation/sample.test.ts" for s in sources if s.language == "vitest")


def test_duplicate_symbols_receive_distinct_ids(tmp_path: Path) -> None:
    writeFile(tmp_path, "ui/src/a.test.ts", "it('same', () => {});\nit('same', () => {});\n")
    ids = [s.sourceId for s in inventory_sources(tmp_path)]
    assert ids == ["ui/src/a.test.ts#same", "ui/src/a.test.ts#same~2"]


def test_repository_inventory_covers_every_test_file() -> None:
    sources = inventory_sources(REPO_ROOT)
    files = {s.file for s in sources}
    javaFiles = {str(p.relative_to(REPO_ROOT)) for p in (REPO_ROOT / "engine-java/src/test/java").rglob("*Test.java")}
    vitestFiles = {str(p.relative_to(REPO_ROOT)) for p in (REPO_ROOT / "ui/src").rglob("*.test.ts*")}
    assert javaFiles <= files
    assert vitestFiles <= files
    assert len({s.sourceId for s in sources}) == len(sources)
    validatorTests = [s for s in sources if s.file.endswith("WorkflowValidatorTest.java")]
    assert len(validatorTests) == 87


def test_committed_migration_map_matches_repository_inventory() -> None:
    corpus = load_corpus(CORPUS_ROOT)
    problems = validate_inventory(corpus, inventory_sources(REPO_ROOT))
    assert [p for p in problems if p.kind != "pending"] == []


def test_validation_reports_unmapped_deleted_and_invalid_records(tmp_path: Path) -> None:
    corpus = load_corpus(CORPUS_ROOT)
    sources = inventory_sources(scratchRepo(tmp_path))
    records: list[dict[str, Any]] = draft_migration_records(sources)
    records = [r for r in records if not r["sourceSymbol"].endswith("plainTest")]
    ghost = copy.deepcopy(records[0])
    ghost.update(sourceId="ui/src/gone.test.ts#gone", sourceFile="ui/src/gone.test.ts", sourceSymbol="gone")
    records.append(ghost)
    records[0].update(disposition="native", reason="")
    records[1].update(disposition="shared", caseIds=[])
    records[2].update(disposition="shared", caseIds=["no.such.case"], behaviorIds=["b"])
    mapCorpus = copy.copy(corpus)
    object.__setattr__(mapCorpus, "migration_map", {"schemaVersion": 1, "records": records})
    kinds = {(p.kind, p.sourceId) for p in validate_inventory(mapCorpus, sources)}
    assert ("unmapped", next(s.sourceId for s in sources if s.symbol.endswith("plainTest"))) in kinds
    assert ("deleted", "ui/src/gone.test.ts#gone") in kinds
    assert ("missing-reason", records[0]["sourceId"]) in kinds
    assert ("shared-without-cases", records[1]["sourceId"]) in kinds
    assert ("unknown-case", records[2]["sourceId"]) in kinds
    assert any(kind == "pending" for kind, _ in kinds)


def test_families_require_fixture_records(tmp_path: Path) -> None:
    corpus = load_corpus(CORPUS_ROOT)
    sources = inventory_sources(scratchRepo(tmp_path))
    records = draft_migration_records(sources)
    for record in records:
        record.pop("family", None)
    mapCorpus = copy.copy(corpus)
    object.__setattr__(mapCorpus, "migration_map", {"schemaVersion": 1, "records": records})
    missing = {p.sourceId for p in validate_inventory(mapCorpus, sources) if p.kind == "missing-family"}
    assert missing == {s.sourceId for s in sources if s.category != "test"}


def test_draft_records_mark_matrix_sources_pending_and_ui_remainder_native() -> None:
    sources = [
        SourceTest("ui/src/components/Foo.test.tsx#renders", "ui/src/components/Foo.test.tsx", "renders",
                   "test", "vitest"),
        SourceTest("ui/src/simulation/simulate.test.ts#routes", "ui/src/simulation/simulate.test.ts", "routes",
                   "test", "vitest"),
        SourceTest("engine-java/src/test/java/io/apitomy/flow/engine/ArchitectureBenchmarkTest.java#A.b",
                   "engine-java/src/test/java/io/apitomy/flow/engine/ArchitectureBenchmarkTest.java", "A.b",
                   "test", "java"),
    ]
    records = {r["sourceFile"]: r for r in draft_migration_records(sources)}
    assert records["ui/src/components/Foo.test.tsx"]["disposition"] == "native"
    assert records["ui/src/components/Foo.test.tsx"]["reason"]
    assert records["ui/src/simulation/simulate.test.ts"]["disposition"] == "pending"
    benchmark = records["engine-java/src/test/java/io/apitomy/flow/engine/ArchitectureBenchmarkTest.java"]
    assert benchmark["disposition"] == "native"


def test_families_require_fixture_ids(tmp_path: Path) -> None:
    corpus = load_corpus(CORPUS_ROOT)
    sources = inventory_sources(scratchRepo(tmp_path))
    records = draft_migration_records(sources)
    family = next(r for r in records if "family" in r)
    family["family"]["fixtureIds"] = []
    mapCorpus = copy.copy(corpus)
    object.__setattr__(mapCorpus, "migration_map", {"schemaVersion": 1, "records": records})
    problems = {(p.kind, p.sourceId) for p in validate_inventory(mapCorpus, sources)}
    assert ("family-without-fixtures", family["sourceId"]) in problems


def test_family_row_ids_cover_java_parameter_sources() -> None:
    assert family_row_ids('@ValueSource(strings = {"", "RUN-START"})') == ["", "RUN-START"]
    assert family_row_ids("@ValueSource(booleans = {false, true})") == ["false", "true"]
    assert family_row_ids("@ValueSource(ints = {1, 2})") == ["1", "2"]
    assert family_row_ids('@EnumSource(value = NodeType.class, names = {"ACTION", "WAIT"})') == ["ACTION", "WAIT"]
    assert family_row_ids('@CsvSource({"1 +, 99, 1, a0", "false, 98, 2, a1"})') == [
        "1 +, 99, 1, a0", "false, 98, 2, a1"]
    assert family_row_ids('@MethodSource("cases")') == []


def test_family_row_ids_cover_vitest_each_arrays() -> None:
    assert family_row_ids("['apply', 'propose'] as const") == ["apply", "propose"]
    assert family_row_ids("[NaN, Infinity, -Infinity]") == ["NaN", "Infinity", "-Infinity"]
    assert family_row_ids("[{ label: 'omitted', position: undefined }, { type: 'tidy' }]") == ["omitted", "tidy"]
    assert family_row_ids("[['unknown kind', raw => raw, 'CODE'], ['null node', r => r, 'X']]") == [
        "unknown kind", "null node"]
    assert family_row_ids("[{ nodeIds: ['node'] }]") == ["{ nodeIds: ['node'] }"]


def test_each_identifier_resolves_to_const_array(tmp_path: Path) -> None:
    writeFile(tmp_path, "ui/src/a.test.ts",
              "const rows: [string, (x: number) => void][] = [\n    ['first', x => x],\n    ['second', x => x],\n];\n"
              "it.each(rows)('row %s', () => {});\n")
    records = draft_migration_records(inventory_sources(tmp_path))
    assert records[0]["family"]["fixtureIds"] == ["first", "second"]


def test_committed_families_all_list_fixture_ids() -> None:
    corpus = load_corpus(CORPUS_ROOT)
    assert [r["sourceId"] for r in corpus.migration_map["records"]
            if "family" in r and not r["family"]["fixtureIds"]] == []
