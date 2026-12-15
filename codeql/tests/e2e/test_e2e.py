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
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="codeql_analysis targets are Linux only"
)

E2E = Path(__file__).resolve().parent
SAMPLE = E2E / "sample"

# The toolchains of the traced builds: their configs in .bazelrc, and the CI
# matrix in .github/workflows/tests.yml. Each with the pattern of the only
# compiler that the compiler report may list. The S-CORE GCC is statically
# linked and extracted through Bazel's action launcher, as its driver. LLVM is
# dynamically linked and extracted by CodeQL itself, as the wrapper script that
# its actions start or as the clang inside it: whichever extraction comes
# first records the compilation.
TOOLCHAINS = {
    "score-gcc-12-x86_64": r"_gcc_12_x86_64_toolchain_pkg/bin/x86_64-unknown-linux-gnu-g\+\+$",
    "score-gcc-12-aarch64": r"_gcc_12_aarch64_toolchain_pkg/bin/aarch64-unknown-linux-gnu-g\+\+$",
    "score-gcc-15-x86_64": r"_gcc_15_x86_64_toolchain_pkg/bin/x86_64-unknown-linux-gnu-g\+\+$",
    "score-gcc-15-aarch64": r"_gcc_15_aarch64_toolchain_pkg/bin/aarch64-unknown-linux-gnu-g\+\+$",
    "llvm": r"(/llvm_toolchain/bin/cc_wrapper\.sh|/bin/clang-[0-9]+)$",
}

# The tracer configuration of the analysis.
BAZEL_LAUNCHERS = E2E.parents[1] / "bazel_launchers.lua"

# A tracer configuration with CodeQL's own matchers only, without those of
# bazel_launchers.lua: the tracer cannot see the statically linked S-CORE GCC.
CODEQL_MATCHERS_ONLY = """
function GetCompatibleVersions() return {'1.0.0'} end
function RegisterExtraConfig() return {cpp = GetRegisteredMatchers('cpp')} end
"""

GOTO_RULE = "cpp/misra/goto-statement-should-not-be-used"
UNION_RULE = "cpp/misra/union-keyword-used"
LINKAGE_RULE = "cpp/misra/external-linkage-not-declared-in-header-file-misra"
DEVIATED_RULE = "cpp/misra/unused-limited-visibility-variable"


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
class Compiler:
    """One entry of the compiler report: a compiler and its number of compilations."""

    path: str
    compilations: int


@dataclass(frozen=True)
class Analysis:
    """The outputs of one `bazel run` of a `codeql_analysis` target.

    Attributes:
        compilers: The compiler report.
        checked_compile_actions: Number of compile actions of the traced build
            that the extraction check compared with the database.
        sarif_categories: The Code Scanning category of each SARIF run.
        query_packs: The query packs of the SARIF, without their libraries.
        findings: The results of the SARIF file.
        integrity_report: Text of the database integrity report, which lists
            the extracted files and the extraction errors.
        deviations_report: Text of the deviations report.
        compliance_summary: Text of the guideline compliance summary.
    """

    compilers: list[Compiler]
    checked_compile_actions: int
    sarif_categories: list[str]
    query_packs: frozenset[str]
    findings: frozenset[Finding]
    integrity_report: str
    deviations_report: str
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


def run_target(
    target: str, toolchain: str, output_dir: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    """Runs a `codeql_analysis` target of codeql/tests/e2e/BUILD with the toolchain's config and `args`.

    The outputs go to `output_dir`; the result holds the standard error.
    """
    bazel = shutil.which("bazelisk") or shutil.which("bazel")
    if bazel is None:
        pytest.fail("Bazel (bazelisk) is required for the end-to-end test")
    return subprocess.run(
        # The traced build uses the same Bazel executable as this run.
        [
            bazel,
            "run",
            target,
            "--",
            f"--output-dir={output_dir}",
            f"--bazel={bazel}",
            f"--build-config={toolchain}",
            *args,
        ],
        cwd=E2E,
        stderr=subprocess.PIPE,
        text=True,
    )


def analyse(target: str, toolchain: str, output_dir: Path) -> Analysis:
    """Runs a `codeql_analysis` target that has to succeed and reads its outputs."""
    run = run_target(target, toolchain, output_dir)
    assert run.returncode == 0, run.stderr
    reports = output_dir / "analysis_reports" / "codeql"
    extraction = json.loads((reports.parent / "codeql.extraction.json").read_text())
    sarif = json.loads((output_dir / "codeql.sarif").read_text())
    return Analysis(
        compilers=[Compiler(**compiler) for compiler in extraction["compilers"]],
        checked_compile_actions=extraction["checked_compile_actions"],
        sarif_categories=[
            run.get("automationDetails", {}).get("id", "") for run in sarif["runs"]
        ],
        query_packs=frozenset(
            extension["name"]
            for run in sarif["runs"]
            for extension in run["tool"].get("extensions", [])
            if extension["name"].endswith("-coding-standards")
            and not extension["name"].startswith("codeql/common-")
        ),
        findings=read_findings(output_dir / "codeql.sarif"),
        integrity_report=(reports / "database_integrity_report.md").read_text(),
        deviations_report=(reports / "deviations_report.md").read_text(),
        compliance_summary=(reports / "guideline_compliance_summary.md").read_text(),
    )


@pytest.fixture(scope="module", params=list(TOOLCHAINS))
def toolchain(request: pytest.FixtureRequest) -> str:
    """The toolchain of the analyses; every test runs once per toolchain."""
    return request.param


@pytest.fixture(scope="module")
def production_alone(
    toolchain: str, tmp_path_factory: pytest.TempPathFactory
) -> Analysis:
    """Analysis of the production target on its own."""
    output_dir = tmp_path_factory.mktemp(f"production-{toolchain}")
    return analyse("//:codeql_production", toolchain, output_dir)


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


def test_only_the_compiler_of_the_toolchain_is_extracted(
    toolchain: str, production_alone: Analysis, testonly_alone: Analysis
):
    """
    Given the sample, built with one toolchain
    When the production target is analysed, and the testonly target with it
    Then the compiler report lists only the compiler of the toolchain
    And one compilation per compile action: production.cpp, then also test_helper.cpp
    """
    for analysis, compilations in ((production_alone, 1), (testonly_alone, 2)):
        assert [c.compilations for c in analysis.compilers] == [compilations]
        assert re.search(TOOLCHAINS[toolchain], analysis.compilers[0].path)
        assert analysis.checked_compile_actions == compilations


def launchers_without_system_headers() -> str:
    """bazel_launchers.lua, but its extractor ignores the compiler's system include paths.

    Like CodeQL with QNX q++ before the fix in bazel_launchers.lua: the
    extractor cannot open headers that the compiler finds.
    """
    mimic = "extractor, '--mimic', compiler,"
    config = BAZEL_LAUNCHERS.read_text()
    assert config.count(mimic) == 1, f"{mimic!r} must occur once in {BAZEL_LAUNCHERS}"
    return config.replace(mimic, f"{mimic} '-nostdinc', '-nostdinc++',")


@pytest.mark.parametrize(
    ("tracing_config", "gap"),
    [
        (CODEQL_MATCHERS_ONLY, "sample/production.cpp: not extracted"),
        (
            launchers_without_system_headers(),
            "sample/production.cpp: extraction aborted: "
            "cannot open source file 'cstdint'",
        ),
    ],
    ids=["compiler-not-traced", "headers-not-found"],
)
def test_compilations_missing_from_the_database_fail_the_run(
    toolchain: str, tmp_path: Path, tracing_config: str, gap: str
):
    """
    Given a statically linked S-CORE GCC
    And a tracer configuration that does not see it, or whose extractor misses
      the compiler's system headers
    When the production target is analysed
    Then the run fails before the analysis and names the compilation and its gap
    """
    if not toolchain.startswith("score-gcc"):
        pytest.skip("CodeQL itself traces the dynamically linked compiler")
    config = tmp_path / "tracing_config.lua"
    config.write_text(tracing_config)

    run = run_target(
        "//:codeql_production",
        toolchain,
        tmp_path,
        f"--extra-tracing-config={config}",
    )

    assert run.returncode == 1, run.stderr
    assert "lacks the code of 1 of 1 compile actions" in run.stderr
    assert f"//sample:production {gap}" in run.stderr
    assert not (tmp_path / "codeql.sarif").exists()


def test_the_sarif_has_a_code_scanning_category(production_alone: Analysis):
    """
    Given the default output prefix `codeql`
    When the production target is analysed
    Then its SARIF has that Code Scanning category
    """
    # CodeQL appends the slash; it marks the category without a run ID.
    assert production_alone.sarif_categories == ["codeql/"]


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
