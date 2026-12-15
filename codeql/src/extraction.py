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
"""Reject empty databases and compilations with extraction errors."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .files import isolated_codeql_environment
from .options import Analysis, Tools


class ExtractionError(RuntimeError):
    """The database contains no traced compilations or has extraction errors."""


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


def check_extraction(tools: Tools, analysis: Analysis, database: Path) -> None:
    """Fail before analysis if extraction yielded nothing or reported errors."""
    decoded = query_compilations(tools, analysis, database)
    compilers = decoded.get("compilers", {}).get("tuples", [])
    compiled = decoded.get("compiledFiles", {}).get("tuples", [])
    aborted = sorted((str(path), str(reason)) for path, reason in compiled if reason)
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
    if not compilers:
        raise ExtractionError(
            "No compilation was traced; check that CodeQL can see the compiler."
        )
    print(
        f"Extraction check: {len(compiled)} extracted source file(s), {len(compilers)} compiler(s); see {report}"
    )
