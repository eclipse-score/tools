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
from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from codeql.src.cli import parse_args, resolve
from codeql.src.options import Phase, QuerySuite

TOOL_ARGS = [
    f"--{name}=/r/{name}"
    for name in (
        "codeql",
        "process-config",
        "recategorize",
        "analysis-report",
        "coding-standards-schema",
        "sarif-schema",
        "coding-standards-sources",
        "codescanning-config",
        "extra-tracing-config",
        "compilations-query",
    )
] + ["--pack=misra-cpp=/r/misra-cpp/qlpack.yml"]


def parse(*extra: str) -> argparse.Namespace:
    """Parse the macro's tool arguments followed by `extra`."""
    return parse_args([*TOOL_ARGS, "--suite=misra-cpp:misra-cpp-default", *extra])


def test_targets_accept_both_communication_and_repeated_flag_style():
    # When targets are given in several styles
    args = parse(
        "--target=//a/...", "--target", "//b/...", "//c:x", "--target=-//a/gen/..."
    )

    # Then all of them are collected in order
    assert args.target == ["//a/...", "//b/...", "//c:x", "-//a/gen/..."]


def test_phases_work_on_a_kept_database():
    # When / Then the old option name is still accepted
    assert parse("--target=//a/...", "--database-path=db").database == "db"
    # And the analysis of a kept database needs no targets
    args = parse("--phase=analyze-database", "--database=db")
    assert args.phase is Phase.ANALYZE_DATABASE and args.target == []
    # And a single phase needs a kept database
    with pytest.raises(SystemExit):
        parse("--target=//a/...", "--phase=create-database")
    # And creating a database needs targets
    with pytest.raises(SystemExit):
        parse("--phase=create-database", "--database=db")


def test_testonly_targets_are_excluded_unless_included():
    # When / Then testonly targets are excluded by default
    assert not parse("--target=//a/...").include_testonly
    # And included on request
    assert parse("--target=//a/...", "--include-testonly").include_testonly


def test_command_line_paths_are_relative_to_the_calling_directory(tmp_path: Path):
    # Given arguments with relative paths
    args = parse(
        "--target=//a/...",
        "--output-dir=out",
        "--database=db",
        "--coding-standards-config=quality/coding-standards.yml",
    )

    # When they are resolved for a `bazel run` from a subdirectory
    run = resolve(args, workspace=tmp_path, cwd=tmp_path / "sub")

    # Then outputs follow the calling directory, the config the workspace
    assert run.analysis.output_dir == tmp_path / "sub" / "out"
    assert run.analysis.sarif == tmp_path / "sub" / "out" / "codeql.sarif"
    assert run.database == tmp_path / "sub" / "db"
    assert run.analysis.coding_standards_config == (
        tmp_path / "quality" / "coding-standards.yml"
    )
    assert run.build.targets == ("//a/...",)


def test_the_sarif_category_defaults_to_the_output_prefix(tmp_path: Path):
    # Given runs for two platforms, one with an explicit category
    common = ("--target=//a/...", "--output-dir=out")
    linux = parse(*common, "--output-prefix=codeql-linux")
    qnx = parse(*common, "--output-prefix=x", "--sarif-category=qnx")

    # When they are resolved
    resolved = [resolve(args, tmp_path, tmp_path) for args in (linux, qnx)]

    # Then each one gets its own Code Scanning category
    assert [run.analysis.sarif_category for run in resolved] == ["codeql-linux", "qnx"]


def test_suites_of_several_packs_run_together(tmp_path: Path):
    # Given a second pack and suites of both packs, one of them twice
    args = parse(
        "--target=//a/...",
        "--output-dir=out",
        "--pack=cert-cpp=/r/cert-cpp/qlpack.yml",
        "--suite=cert-cpp:cert-cpp-l1",
        "--suite=misra-cpp:misra-cpp-default",
    )

    # When they are resolved
    run = resolve(args, tmp_path, tmp_path)

    # Then every suite runs once, in the given order, with its pack at hand
    assert run.analysis.suites == (
        QuerySuite("misra-cpp", "misra-cpp-default"),
        QuerySuite("cert-cpp", "cert-cpp-l1"),
    )
    assert run.tools.packs == {
        "misra-cpp": Path("/r/misra-cpp/qlpack.yml"),
        "cert-cpp": Path("/r/cert-cpp/qlpack.yml"),
    }


def test_a_suite_without_its_pack_is_rejected(capsys: pytest.CaptureFixture[str]):
    # When a suite is given without the pack
    with pytest.raises(SystemExit):
        parse("--target=//a/...", "--suite=misra-cpp-default")

    # Then the error shows the expected form
    assert "<pack>:<suite>" in capsys.readouterr().err
