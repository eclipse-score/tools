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
"""Analysis of a database with the pre-compiled coding-standards query pack."""

from __future__ import annotations

import subprocess
from pathlib import Path

import yaml

from .files import read_yaml
from .options import Analysis, Tools


def pack_root(qlpack: Path, suite: str) -> Path:
    """Root of the pre-compiled query pack; fails if the pack lacks `suite`."""
    root = qlpack.parent
    if not (root / suite).is_file():
        raise RuntimeError(f"Query suite '{suite}' is missing in the pack at {root}")
    return root


def coding_standards_root(common_qlpack: Path) -> Path:
    """Root of the coding-standards sources, from their `cpp/common/src/qlpack.yml`."""
    return common_qlpack.parents[3]


def read_pack_identity(root: Path) -> tuple[str, str]:
    """Name and version from the `qlpack.yml` of a query pack."""
    qlpack = read_yaml(root / "qlpack.yml")
    name, version = qlpack.get("name"), qlpack.get("version")
    if not name or not version:
        raise RuntimeError(
            f"Could not read pack name/version from {root / 'qlpack.yml'}"
        )
    return str(name), str(version)


def query_suite(
    name: str, version: str, suite: str, codescanning_config: Path, output: Path
) -> Path | None:
    """Write a suite that wraps `suite` with the query filters of the code scanning config.

    `codeql database analyze` with an explicit suite ignores the filters of the
    config. Returns `None` if the config has no query filters.
    """
    filters: object = read_yaml(codescanning_config).get("query-filters")
    if isinstance(filters, list) and filters:
        instructions = [{"import": suite, "from": name, "version": version}, *filters]
        output.write_text(
            yaml.safe_dump(instructions, sort_keys=False), encoding="utf-8"
        )
        return output
    else:
        return None


def analyze_database(tools: Tools, analysis: Analysis, database: Path) -> Path:
    """Run the queries on a finalized database and return the SARIF file."""
    root = pack_root(tools.pack, analysis.suite)
    if analysis.query_spec:
        # A single query straight from the sources, e.g. to debug one rule.
        query = analysis.query_spec
        packs = f"--additional-packs={coding_standards_root(tools.coding_standards_sources)}"
    else:
        name, version = read_pack_identity(root)
        suite = query_suite(
            name,
            version,
            analysis.suite,
            analysis.codescanning_config,
            analysis.output_dir / f"{analysis.output_prefix}.qls",
        )
        query = str(suite) if suite else f"{name}@{version}:{analysis.suite}"
        packs = f"--search-path={root}"
    subprocess.run(
        [
            tools.codeql,
            "database",
            "analyze",
            "-j=0",
            database,
            query,
            packs,
            "--format=sarifv2.1.0",
            f"--sarif-category={analysis.sarif_category}",
            f"--output={analysis.sarif}",
        ],
        check=True,
    )
    return analysis.sarif
