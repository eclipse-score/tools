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
"""What the traced build extracted into the database.

The database holds the compilations that the tracer saw: those of dynamically
linked compilers, and those of statically linked compilers that Bazel starts
as an action's command (see `bazel_launchers.lua`). A compiler outside these,
e.g. a statically linked one behind a script, leaves the database without its
compilations, while the analysis still succeeds. So does one that the tracer
sees but that the extractor cannot follow, e.g. without the include paths of
the compiler.

The check therefore compares the database with the compile actions that the
traced build executed: each one that succeeded must have a compilation of its
source file, and that compilation must not have been aborted.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from .build_events import CompileAction
from .files import isolated_codeql_environment
from .options import Analysis, Tools

# Source files whose compile actions are checked. Header parsing and
# preprocessed assembler (`.S`) share the mnemonic of compile actions, but
# CodeQL extracts no assembler.
CHECKED_SUFFIXES = frozenset({".c", ".cc", ".cpp", ".cxx", ".c++", ".C"})

# Missing compilations listed in the error message; the report has all.
LISTED_MISSING = 20


class ExtractionError(RuntimeError):
    """The database lacks compilations of the traced build."""


@dataclass(frozen=True)
class ExtractedCompiler:
    """A compiler seen by the tracer, with its number of compilations in the database.

    `path` is the compiler as the extractor mimicked it: for a dynamically
    linked GCC driver the compiler proper it starts, e.g. `.../cc1plus`; for a
    compiler extracted through a Bazel action launcher, the driver as the
    action names it.
    """

    path: str
    compilations: int


class Gap(StrEnum):
    """Why the database lacks the code of a compile action."""

    # No compilation of its source file: the tracer did not see the compiler.
    NOT_EXTRACTED = "not extracted"
    # The extractor gave up on the source file, e.g. on an `#include` that it
    # could not open although the compiler did.
    ABORTED = "extraction aborted"


@dataclass(frozen=True)
class MissingCompilation:
    """A successful compile action of the traced build whose code the database lacks.

    `detail` holds the errors that aborted the extraction.
    """

    label: str
    source: str
    gap: Gap
    detail: str = ""


def parse_compilers(decoded: dict[str, Any]) -> list[ExtractedCompiler]:
    """Compilers of the decoded query result (`codeql bqrs decode --format=json`), sorted by path."""
    tuples: list[list[Any]] = decoded.get("compilers", {}).get("tuples", [])
    return sorted(
        (ExtractedCompiler(str(path), int(count)) for path, count in tuples),
        key=lambda compiler: compiler.path,
    )


def parse_compiled_files(decoded: dict[str, Any]) -> dict[str, str]:
    """Compiled source files of the decoded query result, with the errors that aborted their extraction.

    A file compiled more than once counts as aborted if one of its extractions was.
    """
    tuples: list[list[Any]] = decoded.get("compiledFiles", {}).get("tuples", [])
    compiled: dict[str, str] = {}
    for path, aborted_by in tuples:
        compiled[str(path)] = compiled.get(str(path)) or str(aborted_by)
    return compiled


def is_checked(action: CompileAction) -> bool:
    """Whether the database has to hold the action's code: it compiled a C/C++ source file successfully.

    A failed action, e.g. with `keep_going`, is reported by the build.
    """
    return action.succeeded and Path(action.source).suffix in CHECKED_SUFFIXES


def missing_compilations(
    actions: Iterable[CompileAction], compiled: dict[str, str], execroot: Path
) -> list[MissingCompilation]:
    """The checked compile actions whose code the database lacks, sorted by source file.

    An action names its source relative to the execution root, where it is a
    symlink into the workspace or an external repository; the database holds
    the resolved path.
    """
    missing: list[MissingCompilation] = []
    for action in filter(is_checked, actions):
        path = os.path.realpath(execroot / action.source)
        if path not in compiled:
            missing.append(
                MissingCompilation(action.label, action.source, Gap.NOT_EXTRACTED)
            )
        elif compiled[path]:
            missing.append(
                MissingCompilation(
                    action.label, action.source, Gap.ABORTED, compiled[path]
                )
            )
    return sorted(missing, key=lambda m: (m.source, m.label))


def missing_message(missing: list[MissingCompilation], checked: int) -> str:
    """Error message that lists the first missing compilations."""
    lines = [
        f"The database lacks the code of {len(missing)} of {checked} compile "
        "actions of the traced build; the analysis would miss it:"
    ]
    for compilation in missing[:LISTED_MISSING]:
        detail = f": {compilation.detail}" if compilation.detail else ""
        lines.append(
            f"  {compilation.label} {compilation.source}: {compilation.gap}{detail}"
        )
    if len(missing) > LISTED_MISSING:
        lines.append(f"  ... {len(missing) - LISTED_MISSING} more in the report")
    lines.append(
        "Either the tracer does not see their compiler, or the extractor does "
        "not see their code like the compiler does. See 'Compilers' in the "
        "README of the CodeQL analysis."
    )
    return "\n".join(lines)


def extraction_problem(
    missing: list[MissingCompilation],
    compilers: list[ExtractedCompiler],
    checked: int,
) -> str | None:
    """Why the extraction check fails; `None` if it passes."""
    if missing:
        problem = missing_message(missing, checked)
    elif not compilers:
        problem = (
            "No compilation was traced. Does a script start a statically "
            "linked compiler? See 'Compilers' in the README of the CodeQL analysis."
        )
    elif not checked:
        problem = (
            "No compile action of the build names its source file with -c, so "
            "the database cannot be checked. Does the toolchain pass the "
            "compiler arguments in a parameter file?"
        )
    else:
        problem = None
    return problem


def query_compilations(
    tools: Tools, analysis: Analysis, database: Path
) -> dict[str, Any]:
    """Decoded result of the extracted-compilations query on a finalized database.

    The query is compiled from source against the CodeQL libraries of the
    bundle, offline, in an isolated CodeQL environment (about 20 seconds).
    """
    bqrs = analysis.output_dir / f"{analysis.output_prefix}.extraction.bqrs"
    with isolated_codeql_environment(tools.codeql, analysis.output_dir) as env:
        subprocess.run(
            [
                tools.codeql,
                "query",
                "run",
                f"--database={database}",
                f"--output={bqrs}",
                "--",
                tools.compilations_query,
            ],
            check=True,
            env=env,
        )
        decoded = subprocess.run(
            [tools.codeql, "bqrs", "decode", "--format=json", "--", bqrs],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        ).stdout
    bqrs.unlink()
    return json.loads(decoded)


def check_extraction(
    tools: Tools,
    analysis: Analysis,
    database: Path,
    actions: list[CompileAction],
    execroot: Path,
) -> list[ExtractedCompiler]:
    """Check a finalized database against the compile actions of its traced build.

    It fails if a checked compile action has no complete compilation, or if
    the database holds no compilation at all. The compilers and the missing
    compilations go to `analysis.extraction_report`; the log gets one line.
    """
    decoded = query_compilations(tools, analysis, database)
    compilers = parse_compilers(decoded)
    checked = sum(map(is_checked, actions))
    missing = missing_compilations(actions, parse_compiled_files(decoded), execroot)
    report = {
        "compilers": [asdict(compiler) for compiler in compilers],
        "checked_compile_actions": checked,
        "missing_compilations": [asdict(compilation) for compilation in missing],
    }
    analysis.extraction_report.parent.mkdir(parents=True, exist_ok=True)
    analysis.extraction_report.write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Extraction check: {checked - len(missing)} of {checked} compile actions"
        f" complete, {len(compilers)} compiler(s); see {analysis.extraction_report}"
    )
    problem = extraction_problem(missing, compilers, checked)
    if problem:
        raise ExtractionError(problem)
    return compilers
