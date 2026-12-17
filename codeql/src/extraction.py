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
"""Check that the CodeQL database has all compiled files, without errors."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from .build_events import CompileAction
from .files import isolated_codeql_environment
from .options import Analysis, Tools


class ExtractionError(RuntimeError):
    """The database is missing compilations or has extraction errors."""


# The C/C++ files that must be in the database. Bazel's CppCompile steps can also
# be for headers and assembler files, which are not checked: CodeQL does not read
# assembler, and it reads a header as part of each source file that includes it.
SOURCE_SUFFIXES = frozenset({".c", ".cc", ".cpp", ".cxx", ".c++", ".C"})
# Keeps the error message readable if many files are missing. The number is
# arbitrary; the extraction report always lists all of them.
MAX_LISTED_MISSING = 20


def query_compilations(
    tools: Tools, analysis: Analysis, database: Path
) -> dict[str, Any]:
    """Decoded result of the extracted-compilations query on a finalized database.

    The Bazel-built pack contains the compiled query and its libraries. The
    isolated CodeQL environment keeps user configuration out of the results.
    """
    bqrs = analysis.output_dir / f"{analysis.analysis_name}.extraction.bqrs"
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
    actions: list[CompileAction] | None = None,
    execroot: Path | None = None,
) -> None:
    """Fail if CodeQL reported errors or did not see all compiled files.

    `actions` and `execroot` come from the traced build. Without them, e.g. for a
    database of an earlier run, missing files cannot be found.
    """
    decoded = query_compilations(tools, analysis, database)
    compilers = decoded.get("compilers", {}).get("tuples", [])
    compiled = decoded.get("compiledFiles", {}).get("tuples", [])
    aborted = sorted((str(path), str(reason)) for path, reason in compiled if reason)
    checked: list[tuple[str, str]] = (
        []
        if actions is None
        else [
            (action.label, action.source)
            for action in actions
            if action.succeeded and Path(action.source).suffix in SOURCE_SUFFIXES
        ]
    )
    extracted_paths = {str(path) for path, _ in compiled}
    # Bazel compiles through symlinks, but the database has the real paths.
    # Sorted, because a parallel build finishes its steps in a different order
    # each time, and the report should not change with it.
    missing = (
        []
        if execroot is None
        else sorted(
            (label, source)
            for label, source in checked
            if os.path.realpath(execroot / source) not in extracted_paths
        )
    )
    report = (
        analysis.output_dir
        / "analysis_reports"
        / f"{analysis.analysis_name}.extraction.json"
    )
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        json.dumps(
            {
                "compilers": [
                    {"path": path, "compilations": count}
                    for path, count in sorted(compilers)
                ],
                "failed_compilations": [
                    {"path": path, "reason": reason} for path, reason in aborted
                ],
                **(
                    {
                        "checked_compile_actions": len(checked),
                        "missing_compilations": [
                            {"target": label, "source": source}
                            for label, source in missing
                        ],
                    }
                    if actions is not None
                    else {}
                ),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    if aborted:
        details = "\n".join(f"  {path}: {reason}" for path, reason in aborted)
        raise ExtractionError(
            f"Extraction failed for {len(aborted)} compilation(s):\n{details}"
        )
    if missing:
        details = "\n".join(
            f"  {label} {source}" for label, source in missing[:MAX_LISTED_MISSING]
        )
        remaining = len(missing) - MAX_LISTED_MISSING
        if remaining > 0:
            details += f"\n  ... {remaining} more in {report}"
        raise ExtractionError(
            f"The database is missing {len(missing)} of {len(checked)} compile action(s):\n{details}"
        )
    if not compilers:
        raise ExtractionError(
            "No compilation was traced; check that CodeQL can see the compiler."
        )
    if actions is not None and not checked:
        raise ExtractionError(
            "No C/C++ compile actions could be checked; the build events have none "
            "with the source after `-c`."
        )
    print(
        f"Extraction check: {len(compiled)} extracted source file(s), {len(compilers)} compiler(s); see {report}"
    )
