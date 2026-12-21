# *******************************************************************************
# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# See the NOTICE file(s) distributed with this work for additional
# information regarding copyright ownership.
#
# This program and the accompanying materials are made available under the
# terms of the Apache License Version 2.0 which is available at
# https://www.apache.org/licenses/LICENSE-2.0
#
# SPDX-License-Identifier: Apache-2.0
# *******************************************************************************
"""End-to-end test of `codeql_analysis`: real traced Bazel builds and CodeQL
analyses of the sample project in this directory.

The sample has a production target and a `testonly` target, each with known
MISRA C++ violations that are marked in the sources. The test analyses each
target on its own and both together, once with every toolchain in TOOLCHAINS.

Needs Linux, Bazel (via bazelisk) and network access: Bazel resolves the
modules without a lockfile and, on the first run, fetches CodeQL and the toolchains. It takes minutes per toolchain, so the
default test run skips this directory (pyproject.toml). CI runs each toolchain
as its own job; run one with
`uv run pytest codeql/tests/e2e/test_e2e.py -k score-gcc-12-x86_64`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NamedTuple

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="codeql_analysis targets are Linux only"
)

E2E = Path(__file__).resolve().parent
SAMPLE = E2E / "sample"

# The toolchains of the traced builds: their configs in .bazelrc, and the CI
# matrix in .github/workflows/tests.yml. The S-CORE GCC is statically linked
# and extracted through Bazel's action launcher. LLVM is dynamically linked,
# started from a wrapper script and extracted by CodeQL itself.
TOOLCHAINS = [
    "score-gcc-12-x86_64",
    "score-gcc-12-aarch64",
    "score-gcc-15-x86_64",
    "score-gcc-15-aarch64",
    "llvm",
]

GOTO_RULE = "cpp/misra/goto-statement-should-not-be-used"
# CodeQL query for MISRA C++:2023 RULE-12-3-1, configured in recategorizations.yml.
UNION_RULE = "cpp/misra/union-keyword-used"
LINKAGE_RULE = "cpp/misra/external-linkage-not-declared-in-header-file-misra"
DEVIATED_RULE = "cpp/misra/unused-limited-visibility-variable"
# One of CodeQL's own queries, part of the suite `cpp-queries:cpp-code-scanning`.
FORMAT_RULE = "cpp/wrong-number-format-arguments"


@dataclass(frozen=True)
class Finding:
    """One result of the SARIF file.

    Attributes:
        rule: Id of the CodeQL query that reported it.
        file: Path of the file, relative to the root of the sample module.
        line: 1-based line the finding starts at, 0 if it has none.
    """

    rule: str
    file: str
    line: int


@dataclass(frozen=True)
class Analysis:
    """The outputs of one `bazel run` of a `codeql_analysis` target.

    Attributes:
        sarif_categories: The Code Scanning category of each SARIF run.
        query_packs: The query packs of the SARIF, without their libraries.
        findings: The results of the SARIF file.
        integrity_report: Text of the database integrity report, which lists
            the extracted files and the extraction errors.
        deviations_report: Text of the deviations report.
        sarif: The SARIF document.
        output_files: Names of the files in the output directory.
        report_files: Names of the files in the report directory.
        compliance_summary: Text of the guideline compliance summary, empty if
            the run did not write one.
    """

    sarif_categories: list[str]
    query_packs: frozenset[str]
    findings: frozenset[Finding]
    integrity_report: str
    deviations_report: str
    sarif: dict[str, Any]
    output_files: frozenset[str]
    report_files: frozenset[str]
    compliance_summary: str


def line_of(file: str, text: str) -> int:
    """Finds the line of the sample that is expected to cause a finding.

    Args:
        file: Path of the file, relative to the root of the sample module.
        text: Text that only the wanted line contains.

    Returns:
        The 1-based number of that line.
    """
    lines = [
        number
        for number, line in enumerate((E2E / file).read_text().splitlines(), start=1)
        if text in line
    ]
    assert len(lines) == 1, f"{text!r} must occur once in {file}"
    return lines[0]


def read_findings(sarif: Path) -> frozenset[Finding]:
    """Reads the results of all runs of a SARIF file.

    A result without a location or a line is kept with an empty file or line
    0, so that the comparison with the expected findings shows it. The same
    finding must not be reported twice.
    """
    findings: list[Finding] = []
    for run in json.loads(sarif.read_text())["runs"]:
        for result in run["results"]:
            locations = result.get("locations") or [{}]
            location = locations[0].get("physicalLocation", {})
            findings.append(
                Finding(
                    rule=result["ruleId"],
                    file=location.get("artifactLocation", {}).get("uri", ""),
                    line=location.get("region", {}).get("startLine", 0),
                )
            )
    duplicates = {finding for finding in findings if findings.count(finding) > 1}
    assert not duplicates, f"reported more than once: {duplicates}"
    return frozenset(findings)


def analyse(
    target: str,
    toolchain: str,
    output_dir: Path,
    analysis_name: str = "codeql",
    extra_args: Sequence[str] = (),
) -> Analysis:
    """Runs one `codeql_analysis` target of the sample module.

    Args:
        target: Label of the target in codeql/tests/e2e/BUILD.
        toolchain: Config of the toolchain in .bazelrc.
        output_dir: Empty directory for the SARIF file and the reports.
        analysis_name: Name of the analysis and its Code Scanning category.
        extra_args: More arguments of the run; they override the ones above.

    Returns:
        The outputs of the run.
    """
    bazel = shutil.which("bazelisk") or shutil.which("bazel")
    if bazel is None:
        pytest.fail("Bazel (bazelisk) is required for the end-to-end test")
    subprocess.run(
        # The traced build uses the same Bazel executable as this run.
        [
            bazel,
            "run",
            target,
            "--",
            f"--output-dir={output_dir}",
            f"--analysis-name={analysis_name}",
            f"--bazel={bazel}",
            f"--build-config={toolchain}",
            *extra_args,
        ],
        cwd=E2E,
        check=True,
    )
    reports = output_dir / "analysis_reports" / analysis_name
    summary = reports / "guideline_compliance_summary.md"
    sarif_path = output_dir / f"{analysis_name}.sarif"
    sarif = json.loads(sarif_path.read_text())
    return Analysis(
        sarif_categories=[
            run.get("automationDetails", {}).get("id", "") for run in sarif["runs"]
        ],
        findings=read_findings(sarif_path),
        integrity_report=(reports / "database_integrity_report.md").read_text(),
        deviations_report=(reports / "deviations_report.md").read_text(),
        sarif=sarif,
        output_files=frozenset(path.name for path in output_dir.iterdir()),
        query_packs=frozenset(
            extension["name"]
            for run in sarif["runs"]
            for extension in run["tool"].get("extensions", [])
            if extension["name"].endswith("-coding-standards")
            and not extension["name"].startswith("codeql/common-")
        ),
        report_files=frozenset(path.name for path in reports.iterdir()),
        compliance_summary=summary.read_text() if summary.exists() else "",
    )


@pytest.fixture(scope="module", params=TOOLCHAINS)
def toolchain(request: pytest.FixtureRequest) -> str:
    """The toolchain of the analyses; every test runs once per toolchain."""
    return request.param


@pytest.fixture(scope="module")
def production_alone(
    toolchain: str, tmp_path_factory: pytest.TempPathFactory
) -> Analysis:
    """Analysis of the production target on its own."""
    output_dir = tmp_path_factory.mktemp(f"production-{toolchain}")
    return analyse("//:codeql_production", toolchain, output_dir, "codeql-production")


@pytest.fixture(scope="module")
def testonly_alone(
    toolchain: str, tmp_path_factory: pytest.TempPathFactory
) -> Analysis:
    """Analysis of the `testonly` target on its own, with `include_testonly`."""
    output_dir = tmp_path_factory.mktemp(f"test_helper-{toolchain}")
    return analyse("//:codeql_test_helper", toolchain, output_dir)


@pytest.fixture(scope="module")
def all_without_testonly(
    toolchain: str, tmp_path_factory: pytest.TempPathFactory
) -> Analysis:
    """Analysis of both targets together, by default without testonly targets."""
    output_dir = tmp_path_factory.mktemp(f"all-{toolchain}")
    return analyse("//:codeql_all", toolchain, output_dir)


@pytest.fixture(scope="module")
def two_standards(toolchain: str, tmp_path_factory: pytest.TempPathFactory) -> Analysis:
    """Analysis of the production target with the MISRA C++ and CERT C++ suites."""
    output_dir = tmp_path_factory.mktemp(f"two_standards-{toolchain}")
    return analyse("//:codeql_two_standards", toolchain, output_dir)


@pytest.fixture(scope="module")
def undeviated_union_members() -> set[Finding]:
    """The union members that status.h marks as findings of the deviated rule.

    production.h has the same union, but there the deviation record applies.
    """
    file = "sample/status.h"
    return {
        Finding(DEVIATED_RULE, file, line_of(file, "std::uint32_t code;")),
        Finding(DEVIATED_RULE, file, line_of(file, "float ratio;")),
    }


@pytest.fixture(scope="module")
def findings_in_production(undeviated_union_members: set[Finding]) -> set[Finding]:
    """The findings that the sources of the production target mark."""
    source, header, control = (
        "sample/production.cpp",
        "sample/production.h",
        "sample/status.h",
    )
    return undeviated_union_members | {
        Finding(GOTO_RULE, source, line_of(source, "goto clamp;")),
        Finding(UNION_RULE, header, line_of(header, "union Register")),
        Finding(UNION_RULE, control, line_of(control, "union Status")),
    }


@pytest.fixture(scope="module")
def findings_in_test_helper() -> set[Finding]:
    """The two findings that the `testonly` test_helper.cpp marks."""
    file = "sample/test_helper.cpp"
    return {
        Finding(GOTO_RULE, file, line_of(file, "goto clamp;")),
        Finding(LINKAGE_RULE, file, line_of(file, "std::int32_t ClampForTest(")),
    }


def test_production_target_reports_its_marked_violations(
    production_alone: Analysis, findings_in_production: set[Finding]
):
    """
    Given the production target, whose sources mark their violations
    When it is analysed on its own
    Then exactly the marked findings are reported, with rule, file and line
    """
    assert production_alone.findings == findings_in_production


def test_testonly_target_reports_its_own_code_and_its_dependency(
    testonly_alone: Analysis,
    findings_in_test_helper: set[Finding],
    findings_in_production: set[Finding],
):
    """
    Given the testonly target, which depends on the production target
    When it is analysed on its own, with `include_testonly`
    Then the findings are those marked in its source file
    And those of the production target, which the build compiles as its dependency
    """
    assert testonly_alone.findings == findings_in_test_helper | findings_in_production


def test_default_reports_only_production_code(
    all_without_testonly: Analysis, findings_in_production: set[Finding]
):
    """
    Given both targets, selected by a wildcard pattern
    When they are analysed with the default settings
    Then the findings are those marked in the production code
    And neither the testonly nor the manual source file is extracted
    """
    assert all_without_testonly.findings == findings_in_production
    assert "sample/production.cpp" in all_without_testonly.integrity_report
    assert "test_helper.cpp" not in all_without_testonly.integrity_report
    assert "manual.cpp" not in all_without_testonly.integrity_report


def test_deviation_record_removes_only_the_findings_in_its_scope(
    production_alone: Analysis, undeviated_union_members: set[Finding]
):
    """
    Given the same union with unused members in production.h and in status.h
    And a deviation record for the rule that is limited to production.h
    When the production target is analysed
    Then the record is valid
    And the rule reports the members in status.h, but not those in production.h
    """
    assert re.search(
        r"\b1 valid deviation records and 0 invalid deviation records\b",
        production_alone.deviations_report,
    )
    reported = {
        finding
        for finding in production_alone.findings
        if finding.rule == DEVIATED_RULE
    }
    assert reported == undeviated_union_members


def test_no_run_has_extraction_errors(
    production_alone: Analysis,
    testonly_alone: Analysis,
    all_without_testonly: Analysis,
):
    """
    Given the sample, which the toolchain builds without errors
    When any of the analyses has run
    Then its database integrity report lists no extraction error
    """
    for analysis in (production_alone, testonly_alone, all_without_testonly):
        assert re.search(
            r"^ - 0 errors reported$", analysis.integrity_report, re.MULTILINE
        )


# One toolchain is enough: Bazel treats build tools the same with each.
@pytest.mark.parametrize("toolchain_config", ["score-gcc-12-x86_64"])
def test_a_build_tool_is_neither_analysed_nor_reported_as_missing(
    toolchain_config: str, tmp_path: Path
):
    """
    Given production code that includes a header generated by a C++ build tool
    When it is analysed
    Then the run succeeds and reports the finding in the production code
    And the source of the build tool is not in the database
    """
    analysis = analyse("//:codeql_generated", toolchain_config, tmp_path)

    file = "sample/generated.cpp"
    assert (
        Finding(LINKAGE_RULE, file, line_of(file, "std::int32_t Limit("))
        in analysis.findings
    )
    assert file in analysis.integrity_report
    assert "generator.cpp" not in analysis.integrity_report


class CodeScanningRuns(NamedTuple):
    """Two analyses of the same database of the sample target `security`."""

    # With a MISRA C++ suite and CodeQL's code scanning suite.
    with_misra: Analysis
    # With CodeQL's code scanning suite only.
    alone: Analysis


# One toolchain is enough: the tests check which queries run, not the compiler.
@pytest.fixture(scope="module", params=["score-gcc-12-x86_64"])
def code_scanning(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> CodeScanningRuns:
    """Analyse the target `security` twice, but trace its build only once.

    The first run keeps its database; the second run only analyses it.
    """
    database = tmp_path_factory.mktemp("code_scanning") / "database"
    with_misra = analyse(
        "//:codeql_code_scanning",
        request.param,
        tmp_path_factory.mktemp("with_misra"),
        extra_args=[f"--database={database}"],
    )
    alone = analyse(
        "//:codeql_code_scanning_only",
        request.param,
        tmp_path_factory.mktemp("alone"),
        # A second build would fail with this Bazel, so the saved database must be used.
        extra_args=[
            f"--database={database}",
            "--phase=analyze-database",
            "--bazel=/bin/false",
        ],
    )
    return CodeScanningRuns(with_misra, alone)


def test_code_scanning_queries_run_together_with_a_coding_standard(
    code_scanning: CodeScanningRuns,
):
    """
    Given a source file with a problem that one of CodeQL's own queries reports
    When it is analysed with a MISRA C++ suite and CodeQL's code scanning suite
    Then one SARIF run has the rules of both suites, and the problem is reported
    And each metric, e.g. the number of lines, refers to the rule it belongs to
    And the compliance summary still covers MISRA C++
    """
    analysis = code_scanning.with_misra

    assert len(analysis.sarif["runs"]) == 1
    run = analysis.sarif["runs"][0]
    rules = [rule["id"] for rule in run["tool"]["driver"]["rules"]]
    assert {GOTO_RULE, FORMAT_RULE} <= set(rules)
    metrics = run["properties"]["metricResults"]
    assert metrics
    for metric in metrics:
        assert rules[metric["rule"]["index"]] == metric["rule"]["id"]
        assert rules[metric["ruleIndex"]] == metric["ruleId"]
    file = "sample/security.cpp"
    assert (
        Finding(FORMAT_RULE, file, line_of(file, "std::printf(")) in analysis.findings
    )
    assert "MISRA C++:2023" in analysis.compliance_summary


def test_without_a_coding_standard_there_is_no_compliance_summary(
    code_scanning: CodeScanningRuns,
):
    """
    Given the same source file
    When it is analysed with CodeQL's code scanning suite only
    Then the problem is reported
    And there is no compliance summary, which would claim compliance although
        no guideline was checked
    And the other reports are still written
    """
    analysis = code_scanning.alone

    file = "sample/security.cpp"
    assert (
        Finding(FORMAT_RULE, file, line_of(file, "std::printf(")) in analysis.findings
    )
    assert "guideline_compliance_summary.md" not in analysis.report_files
    assert {
        "database_integrity_report.md",
        "deviations_report.md",
    } <= analysis.report_files


def test_the_sarif_has_a_code_scanning_category(production_alone: Analysis):
    """
    Given the analysis name `codeql-production`
    When the production target is analysed
    Then its SARIF has that Code Scanning category
    """
    # CodeQL appends the slash; it marks the category without a run ID.
    assert production_alone.sarif_categories == ["codeql-production/"]


@pytest.mark.parametrize(
    ("tracer_options", "error"),
    [
        ("'-nostdinc', '-nostdinc++',", "cstdint"),
        (
            "'-include', '/nonexistent/forced-header.h',",
            "There was an error during this compilation",
        ),
    ],
    ids=[
        "score-gcc-12-x86_64-missing-system-header",
        "score-gcc-12-x86_64-missing-forced-header",
    ],
)
def test_extraction_error_fails_before_analysis(
    tmp_path: Path, tracer_options: str, error: str
):
    """The build succeeds, but CodeQL reports an error during extraction."""
    bazel = shutil.which("bazelisk") or shutil.which("bazel")
    if bazel is None:
        pytest.fail("Bazel (bazelisk) is required for the end-to-end test")
    config = (E2E.parents[1] / "bazel_launchers.lua").read_text()
    mimic = "extractor, '--mimic', compiler,"
    assert config.count(mimic) == 1
    tracer = tmp_path / "tracer.lua"
    tracer.write_text(config.replace(mimic, f"{mimic} {tracer_options}"))
    # A previous successful run must not leave an uploadable stale SARIF.
    (tmp_path / "codeql.sarif").write_text("old result")
    run = subprocess.run(
        [
            bazel,
            "run",
            "//:codeql_production",
            "--",
            f"--output-dir={tmp_path}",
            f"--bazel={bazel}",
            "--build-config=score-gcc-12-x86_64",
            f"--extra-tracing-config={tracer}",
        ],
        cwd=E2E,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 1, run.stderr
    assert "Extraction failed" in run.stderr
    assert "production.cpp" in run.stderr
    assert error in run.stderr
    assert not (tmp_path / "codeql.sarif").exists()


@pytest.mark.parametrize("build_config", ["score-gcc-12-x86_64"])
def test_untraced_compiler_fails_before_analysis(tmp_path: Path, build_config: str):
    """
    Given a build that works, but whose compiler CodeQL cannot see
    When it is analysed
    Then the run fails and names the missing file, instead of finding nothing
    """
    bazel = shutil.which("bazelisk") or shutil.which("bazel")
    if bazel is None:
        pytest.fail("Bazel (bazelisk) is required for the end-to-end test")
    # The S-CORE GCC is statically linked, so CodeQL only sees it with the help of
    # bazel_launchers.lua. This config file replaces it and leaves that help out: it
    # only has CodeQL's own rules for finding a compiler.
    tracer = tmp_path / "tracer.lua"
    tracer.write_text(
        "function GetCompatibleVersions() return {'1.0.0'} end\n"
        "function RegisterExtraConfig() return {cpp = GetRegisteredMatchers('cpp')} end\n"
    )
    run = subprocess.run(
        [
            bazel,
            "run",
            "//:codeql_production",
            "--",
            f"--output-dir={tmp_path}",
            f"--bazel={bazel}",
            f"--build-config={build_config}",
            f"--extra-tracing-config={tracer}",
        ],
        cwd=E2E,
        capture_output=True,
        text=True,
    )
    assert run.returncode != 0, run.stderr
    assert "The database is missing" in run.stderr
    assert "production.cpp" in run.stderr
    assert not (tmp_path / "codeql.sarif").exists()


def test_the_sarif_has_sorted_rules_and_artifacts_with_valid_references(
    production_alone: Analysis,
    testonly_alone: Analysis,
    all_without_testonly: Analysis,
):
    """The real analyses write sorted rules and artifacts with valid references."""
    for analysis in (production_alone, testonly_alone, all_without_testonly):
        for run in analysis.sarif["runs"]:
            rules = [rule["id"] for rule in run["tool"]["driver"]["rules"]]
            artifacts = run.get("artifacts", [])
            uris = [artifact["location"]["uri"] for artifact in artifacts]
            assert rules == sorted(rules)
            assert uris == sorted(uris)
            for position, artifact in enumerate(artifacts):
                assert artifact["location"].get("index", position) == position
            for result in run["results"]:
                for index in (
                    result.get("ruleIndex"),
                    result.get("rule", {}).get("index"),
                ):
                    if index is not None:
                        assert 0 <= index < len(rules)
                        assert rules[index] == result["ruleId"]
                for location in result.get("locations", []):
                    artifact = location.get("physicalLocation", {}).get(
                        "artifactLocation", {}
                    )
                    if "index" in artifact:
                        assert "uri" not in artifact
                        assert 0 <= artifact["index"] < len(artifacts)
        assert not [name for name in analysis.output_files if "normalized" in name]


def test_suites_of_two_standards_run_together(
    two_standards: Analysis, findings_in_production: set[Finding]
):
    """
    Given the production target with the MISRA C++ and the CERT C++ suite
    When it is analysed
    Then one SARIF holds the queries of both packs and still every MISRA finding
    And the compliance summary covers both standards
    """
    assert two_standards.query_packs == {
        "codeql/misra-cpp-coding-standards",
        "codeql/cert-cpp-coding-standards",
    }
    assert two_standards.findings >= findings_in_production
    assert "MISRA C++:2023" in two_standards.compliance_summary
    assert "CERT C++ 2016" in two_standards.compliance_summary


@pytest.fixture(scope="module", params=["score-gcc-12-x86_64"])
def configured_sarif(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> dict[str, Any]:
    """Create a database in one run and analyse it in a second one.

    Both runs start in a subdirectory and get relative paths.
    """
    bazel = shutil.which("bazelisk") or shutil.which("bazel")
    if bazel is None:
        pytest.fail("Bazel (bazelisk) is required for the end-to-end test")
    output = tmp_path_factory.mktemp("configured")
    database = output / "database"
    args = [
        bazel,
        "run",
        "//:codeql_configured",
        "--",
        f"--output-dir={os.path.relpath(output, SAMPLE)}",
        f"--database={os.path.relpath(database, SAMPLE)}",
        f"--bazel={bazel}",
        f"--build-config={request.param}",
    ]
    subprocess.run([*args, "--phase=create-database"], cwd=SAMPLE, check=True)
    assert database.is_dir()
    assert not (output / "codeql.sarif").exists()
    # A second build would fail with this Bazel, so the saved database must be used.
    subprocess.run(
        [*args, "--phase=analyze-database", "--bazel=/bin/false"],
        cwd=SAMPLE,
        check=True,
    )
    return json.loads((output / "codeql.sarif").read_text())


def test_query_filter_excludes_goto_but_keeps_union_findings(
    configured_sarif: dict[str, Any],
):
    """filtered-queries.yml turns the goto rule off; the union rule still has findings."""
    rules = {
        result["ruleId"]
        for run in configured_sarif["runs"]
        for result in run["results"]
    }
    assert GOTO_RULE not in rules
    assert UNION_RULE in rules


def test_query_filter_keeps_both_standards(configured_sarif: dict[str, Any]):
    """With query filters, the rules of MISRA C++ and CERT C++ still run together."""
    packs = {
        extension["name"]
        for run in configured_sarif["runs"]
        for extension in run["tool"]["extensions"]
    }
    assert "codeql/misra-cpp-coding-standards" in packs
    assert "codeql/cert-cpp-coding-standards" in packs


def test_recategorization_changes_the_obligation_in_sarif(
    configured_sarif: dict[str, Any],
):
    """RULE-12-3-1 becomes mandatory; the SARIF still shows that it was required."""
    rules = [
        rule
        for run in configured_sarif["runs"]
        for rule in run["tool"]["driver"]["rules"]
        if rule["id"] == UNION_RULE
    ]
    assert len(rules) == 1
    tags = rules[0]["properties"]["tags"]
    obligations = [tag for tag in tags if tag.startswith("external/misra/obligation/")]
    assert obligations == ["external/misra/obligation/mandatory"]
    assert "external/misra/original-obligation/required" in tags
