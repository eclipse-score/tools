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
target on its own and both together.

Needs Linux, Bazel (via bazelisk) and network access: Bazel resolves the
modules without a lockfile and, on the first run, fetches CodeQL. It takes minutes, so the default test run skips this directory
(pyproject.toml); run it with `uv run pytest codeql/tests/e2e/test_e2e.py`.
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
class Analysis:
    """The outputs of one `bazel run` of a `codeql_analysis` target.

    Attributes:
        findings: The results of the SARIF file.
        integrity_report: Text of the database integrity report, which lists
            the extracted files and the extraction errors.
        deviations_report: Text of the deviations report.
    """

    findings: frozenset[Finding]
    integrity_report: str
    deviations_report: str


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


def analyse(target: str, output_dir: Path) -> Analysis:
    """Runs one `codeql_analysis` target of the sample module.

    Args:
        target: Label of the target in codeql/tests/e2e/BUILD.
        output_dir: Empty directory for the SARIF file and the reports.

    Returns:
        The outputs of the run.
    """
    bazel = shutil.which("bazelisk") or shutil.which("bazel")
    if bazel is None:
        pytest.fail("Bazel (bazelisk) is required for the end-to-end test")
    subprocess.run(
        # The traced build uses the same Bazel executable as this run.
        [bazel, "run", target, "--", f"--output-dir={output_dir}", f"--bazel={bazel}"],
        cwd=E2E,
        check=True,
    )
    reports = output_dir / "analysis_reports" / "codeql"
    return Analysis(
        findings=read_findings(output_dir / "codeql.sarif"),
        integrity_report=(reports / "database_integrity_report.md").read_text(),
        deviations_report=(reports / "deviations_report.md").read_text(),
    )


@pytest.fixture(scope="module")
def production_alone(tmp_path_factory: pytest.TempPathFactory) -> Analysis:
    """Analysis of the production target on its own."""
    return analyse("//:codeql_production", tmp_path_factory.mktemp("production"))


@pytest.fixture(scope="module")
def testonly_alone(tmp_path_factory: pytest.TempPathFactory) -> Analysis:
    """Analysis of the `testonly` target on its own, with `include_testonly`."""
    return analyse("//:codeql_test_helper", tmp_path_factory.mktemp("test_helper"))


@pytest.fixture(scope="module")
def all_without_testonly(tmp_path_factory: pytest.TempPathFactory) -> Analysis:
    """Analysis of both targets together, by default without testonly targets."""
    return analyse("//:codeql_all", tmp_path_factory.mktemp("all"))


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


@pytest.mark.parametrize(
    "analysis", ["production_alone", "testonly_alone", "all_without_testonly"]
)
def test_no_run_has_extraction_errors(analysis: str, request: pytest.FixtureRequest):
    """
    Given the sample, which the LLVM toolchain builds without errors
    When any of the analyses has run
    Then its database integrity report lists no extraction error
    """
    report = request.getfixturevalue(analysis).integrity_report
    assert re.search(r"^ - 0 errors reported$", report, re.MULTILINE)
