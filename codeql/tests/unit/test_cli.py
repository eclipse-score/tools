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
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from codeql.src import cli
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
    # Analysis of a kept database needs no targets
    args = parse("--phase=analyze-database", "--database=db")
    assert args.phase is Phase.ANALYZE_DATABASE and args.target == []
    # And a single phase needs a kept database
    with pytest.raises(SystemExit):
        parse("--target=//a/...", "--phase=create-database")
    # And creating a database needs targets
    with pytest.raises(SystemExit):
        parse("--phase=create-database", "--database=db")


def test_analyze_database_rejects_an_existing_incomplete_database(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    # A previous create-database run can fail after leaving a finalized database.
    def reject(*_args: object) -> None:
        raise cli.ExtractionError("extraction aborted")

    def unexpected_analysis(*_args: object) -> None:
        pytest.fail("analysis must not run after the extraction check fails")

    # The pack of these arguments does not exist.
    monkeypatch.setattr(cli, "resolve_suites", Mock())
    monkeypatch.setattr(cli, "check_extraction", reject)
    monkeypatch.setattr(cli, "analyse", unexpected_analysis)
    args = parse("--phase=analyze-database", "--database=db", "--output-dir=out")
    run = resolve(args, workspace=tmp_path, cwd=tmp_path)
    with pytest.raises(cli.ExtractionError, match="extraction aborted"):
        cli.execute(run, tmp_path / "database")


def test_failed_extraction_command_removes_previous_sarif(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """A failed extraction query must not leave an old result available for upload."""
    sarif = tmp_path / "codeql.sarif"
    sarif.write_text("old result")

    def fail_query(*_args: object) -> None:
        raise subprocess.CalledProcessError(1, "codeql query run")

    # The pack of these arguments does not exist.
    monkeypatch.setattr(cli, "resolve_suites", Mock())
    monkeypatch.setattr(cli, "check_extraction", fail_query)
    args = [
        *TOOL_ARGS,
        "--suite=misra-cpp:misra-cpp-default",
        "--phase=analyze-database",
        f"--database={tmp_path / 'db'}",
        f"--output-dir={tmp_path}",
    ]

    with pytest.raises(subprocess.CalledProcessError):
        cli.main(args)

    assert not sarif.exists()


def test_command_line_paths_are_relative_to_the_calling_directory(tmp_path: Path):
    # Given arguments with relative paths
    args = parse(
        "--target=//a/...",
        "--output-dir=out",
        "--analysis-name=linux-gcc",
        "--database=db",
        "--coding-standards-config=quality/coding-standards.yml",
    )

    # When they are resolved for a `bazel run` from a subdirectory
    run = resolve(args, workspace=tmp_path, cwd=tmp_path / "sub")

    # Then outputs follow the calling directory, the config the workspace
    assert run.analysis.output_dir == tmp_path / "sub" / "out"
    assert run.analysis.sarif == tmp_path / "sub" / "out" / "linux-gcc.sarif"
    assert run.database == tmp_path / "sub" / "db"
    assert run.analysis.coding_standards_config == (
        tmp_path / "quality" / "coding-standards.yml"
    )
    assert run.build.targets == ("//a/...",)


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


def test_a_misspelled_suite_fails_before_the_build(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
):
    # Given a pack without the requested suite, and the SARIF of an earlier run
    suites = tmp_path / "pack" / "codeql-suites"
    suites.mkdir(parents=True)
    (suites / "cert-cpp-l1.qls").write_text("")
    sarif = tmp_path / "codeql.sarif"
    sarif.write_text("old result")
    build = Mock()
    monkeypatch.setattr(cli, "create_database", build)

    # When the analysis runs
    exit_code = cli.main(
        [
            *TOOL_ARGS,
            f"--pack=cert-cpp={tmp_path}/pack/qlpack.yml",
            "--suite=cert-cpp:cert-cpp-l11",
            "--target=//a/...",
            f"--database={tmp_path}/db",
            f"--output-dir={tmp_path}",
        ]
    )

    # Then it fails with the suites of the pack, without a build or a stale SARIF
    assert exit_code == 1
    assert "are: cert-cpp-l1" in capsys.readouterr().err
    build.assert_not_called()
    assert not sarif.exists()
