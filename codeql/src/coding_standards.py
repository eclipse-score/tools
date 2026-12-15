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
"""Steps of the CodeQL Coding Standards workflow after the analysis.

Deviations are applied before, while the database is created (see `database`).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .files import read_yaml
from .options import Analysis, Tools


def recategorize_sarif(tools: Tools, config: Path, sarif: Path) -> None:
    """Apply the guideline recategorizations of a `coding-standards.yml` to the SARIF, in place."""
    if not config.is_file():
        raise RuntimeError(f"Coding standards config not found: {config}")
    # The recategorization script fails on configs that only contain deviations.
    elif read_yaml(config).get("guideline-recategorizations"):
        recategorized = sarif.with_name(sarif.name + ".recategorized")
        subprocess.run(
            [
                tools.recategorize,
                "--coding-standards-schema-file",
                tools.coding_standards_schema,
                "--sarif-schema-file",
                tools.sarif_schema,
                config,
                sarif,
                recategorized,
            ],
            check=True,
        )
        os.replace(recategorized, sarif)


def write_analysis_report(tools: Tools, analysis: Analysis, database: Path) -> None:
    """Write the compliance reports to `analysis_reports/<analysis-name>/`.

    A failure is reported but does not fail the run. The report queries are
    pre-compiled and vendor their dependencies (see `codeql_coding_standards`
    in codeql_release_pack.bzl), so they run offline. An empty `$HOME` per run
    keeps the user's CodeQL configuration, such as `--rows`, out of the reports.
    """
    reports = analysis.output_dir / "analysis_reports" / analysis.analysis_name
    shutil.rmtree(reports, ignore_errors=True)
    env = dict(os.environ)
    env["PATH"] = f"{tools.codeql.parent}{os.pathsep}{env.get('PATH', '')}"
    with tempfile.TemporaryDirectory(
        prefix="codeql_home_", dir=analysis.output_dir
    ) as home:
        env["HOME"] = home
        result = subprocess.run(
            [tools.analysis_report, database, analysis.sarif, reports],
            capture_output=True,
            text=True,
            env=env,
        )
    for stream in (result.stdout, result.stderr):
        if stream.strip():
            print(stream.strip())
    if result.returncode:
        print(
            f"WARNING: analysis_report exited with code {result.returncode}",
            file=sys.stderr,
        )
