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

from pathlib import Path

import pytest

from codeql.src.build_events import CompileAction
from codeql.src.extraction import (
    LISTED_MISSING,
    ExtractedCompiler,
    Gap,
    MissingCompilation,
    extraction_problem,
    missing_compilations,
    missing_message,
    parse_compiled_files,
    parse_compilers,
)

GCC = "/toolchain/libexec/gcc/x86_64-linux/12/cc1plus"
HOST = "/usr/libexec/gcc/x86_64-linux-gnu/13/cc1"


def test_compilers_of_the_query_result_are_sorted_by_path():
    # Given the decoded query result
    decoded = {"compilers": {"tuples": [[HOST, 2], [GCC, 40]]}}

    # When it is parsed
    compilers = parse_compilers(decoded)

    # Then every compiler comes with its number of compilations
    assert compilers == [ExtractedCompiler(GCC, 40), ExtractedCompiler(HOST, 2)]


def test_an_empty_database_has_no_compilers():
    # When / Then a result without rows has no compilers
    assert parse_compilers({"compilers": {"tuples": []}}) == []


def test_aborted_extraction_wins_over_a_complete_one_of_the_same_file():
    # Given a file extracted twice, once aborted, and a file extracted completely
    decoded = {
        "compiledFiles": {
            "tuples": [
                ["/w/a.cpp", ""],
                ["/w/a.cpp", "cannot open source file 'cstdint'"],
                ["/w/b.cpp", ""],
            ]
        }
    }

    # When / Then the first counts as aborted, the second as complete
    assert parse_compiled_files(decoded) == {
        "/w/a.cpp": "cannot open source file 'cstdint'",
        "/w/b.cpp": "",
    }


@pytest.fixture
def execroot(tmp_path: Path) -> Path:
    """An execution root whose `pkg` is a symlink into the workspace, as in Bazel's."""
    workspace = tmp_path / "workspace"
    (workspace / "pkg").mkdir(parents=True)
    root = tmp_path / "execroot"
    root.mkdir()
    (root / "pkg").symlink_to(workspace / "pkg")
    return root


def test_compile_actions_are_matched_with_the_resolved_source_files(execroot: Path):
    # Given compile actions, and a database with a complete and an aborted compilation
    workspace = execroot.parent / "workspace" / "pkg"
    actions = [
        CompileAction("//pkg:a", "pkg/a.cpp", succeeded=True),
        CompileAction("//pkg:b", "pkg/b.cc", succeeded=True),
        CompileAction("//pkg:c", "pkg/c.c", succeeded=True),
    ]
    compiled = {str(workspace / "a.cpp"): "", str(workspace / "b.cc"): "cannot open"}

    # When the missing compilations are determined
    missing = missing_compilations(actions, compiled, execroot)

    # Then the aborted and the not extracted one are missing
    assert missing == [
        MissingCompilation("//pkg:b", "pkg/b.cc", Gap.ABORTED, "cannot open"),
        MissingCompilation("//pkg:c", "pkg/c.c", Gap.NOT_EXTRACTED),
    ]


def test_failed_actions_headers_and_assembler_are_not_checked(execroot: Path):
    # Given compile actions that failed or have no C/C++ source file
    actions = [
        CompileAction("//pkg:failed", "pkg/failed.cpp", succeeded=False),
        CompileAction("//pkg:header", "pkg/header.h", succeeded=True),
        CompileAction("//pkg:asm", "pkg/start.S", succeeded=True),
    ]

    # When / Then none of them is missing from an empty database
    assert missing_compilations(actions, {}, execroot) == []


def test_the_message_lists_the_first_missing_compilations():
    # Given more missing compilations than the message lists
    missing = [
        MissingCompilation(f"//pkg:{n}", f"pkg/{n}.cpp", Gap.NOT_EXTRACTED)
        for n in range(LISTED_MISSING + 2)
    ] + [MissingCompilation("//pkg:z", "pkg/z.cpp", Gap.ABORTED, "cannot open")]

    # When the message is built
    message = missing_message(missing, checked=40)

    # Then it counts all, names the first ones with their gap and refers to the rest
    assert f"lacks the code of {len(missing)} of 40 compile actions" in message
    assert "//pkg:0 pkg/0.cpp: not extracted" in message
    assert f"//pkg:{LISTED_MISSING} " not in message
    assert "... 3 more in the report" in message


def test_a_complete_extraction_passes():
    # Given checked compile actions that all have complete compilations
    compilers = [ExtractedCompiler(GCC, 3)]

    # When / Then the check finds no problem
    assert extraction_problem([], compilers, checked=3) is None


def test_an_empty_database_fails():
    # Given a database without any compilation
    # When / Then the check fails and points to the compilers
    assert "No compilation was traced" in (extraction_problem([], [], checked=0) or "")


def test_a_build_without_checkable_compile_actions_fails():
    # Given compilations in the database, but no compile action that names its
    # source file with -c, e.g. because the arguments are in a parameter file
    compilers = [ExtractedCompiler(GCC, 3)]

    # When the check runs
    problem = extraction_problem([], compilers, checked=0)

    # Then it fails instead of passing with "0 of 0"
    assert problem is not None and "parameter file" in problem
