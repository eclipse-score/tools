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
"""Check extracted compilations against CodeQL diagnostics and the traced build."""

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


# C/C++ sources; CppCompile also includes headers and assembler.
SOURCE_SUFFIXES = frozenset({".c", ".cc", ".cpp", ".cxx", ".c++", ".C"})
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
    """Reject failed or missing extractions, including those missed by the tracer."""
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
            if action.succeeded
            and action.source is not None
            and Path(action.source).suffix in SOURCE_SUFFIXES
        ]
    )
    unknown = sorted(
        action.label
        for action in (actions or [])
        if action.succeeded and action.source is None
    )
    extracted_paths = {str(path) for path, _ in compiled}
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
                        "uncheckable_targets": unknown,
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
    if unknown:
        details = "\n".join(f"  {label}" for label in unknown[:MAX_LISTED_MISSING])
        raise ExtractionError(
            "Cannot check compile actions whose source is in a parameter file:\n"
            f"{details}\nSee {report} for the full list."
        )
    if not compilers:
        raise ExtractionError(
            "No compilation was traced; check that CodeQL can see the compiler."
        )
    if actions is not None and not checked:
        raise ExtractionError(
            "No C/C++ compile actions could be checked; check whether the compiler "
            "arguments are passed in a parameter file."
        )
    print(
        f"Extraction check: {len(compiled)} extracted source file(s), {len(compilers)} compiler(s); see {report}"
    )
