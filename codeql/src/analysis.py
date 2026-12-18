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
"""Analysis of a database with pre-compiled query packs."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import yaml

from .files import read_yaml
from .options import Analysis, QuerySuite, Tools

SUITES_DIR = "codeql-suites"
# Suites of `cpp-queries` that are rejected, with the reason. They are the query
# set of LGTM.com, the predecessor of GitHub Code Scanning. Besides checks that
# `cpp-security-and-quality` also has, they run the query `cpp/alert-suppression`:
# it turns comments such as `// lgtm[...]` or `// codeql[...]` into suppressions,
# for the findings of all suites, without a deviation record.
REJECTED_SUITES = {
    QuerySuite("cpp-queries", name): (
        "comments in the source would suppress findings without a deviation "
        "record; use cpp-queries:cpp-security-and-quality instead"
    )
    for name in ("cpp-lgtm", "cpp-lgtm-full")
}


class SuiteError(RuntimeError):
    """A configured query suite does not exist."""


@dataclass(frozen=True)
class PackSuite:
    """A query suite with the pack that holds it."""

    # Root of the pre-compiled pack.
    root: Path
    # Name and version from the pack's `qlpack.yml`.
    pack_name: str
    pack_version: str
    # Suite file, relative to `root`.
    path: str

    @property
    def spec(self) -> str:
        """The suite as a CodeQL query specifier."""
        return f"{self.pack_name}@{self.pack_version}:{self.path}"


def resolve_suite(packs: dict[str, Path], suite: QuerySuite) -> PackSuite:
    """Find a suite in the pre-compiled packs.

    Fails if the pack or the suite is missing, or if the suite is rejected.
    """
    if suite in REJECTED_SUITES:
        raise SuiteError(
            f"Query suite '{suite}' is not allowed: {REJECTED_SUITES[suite]}"
        )
    if suite.pack not in packs:
        raise SuiteError(
            f"Query suite '{suite}': pack '{suite.pack}' is not available; "
            f"name it in the `suites` of the codeql_analysis target"
        )
    root = packs[suite.pack].parent
    path = f"{SUITES_DIR}/{suite.name}.qls"
    if not (root / path).is_file():
        available = sorted(file.stem for file in (root / SUITES_DIR).glob("*.qls"))
        raise SuiteError(
            f"Query suite '{suite}' is missing; the suites of pack "
            f"'{suite.pack}' are: {', '.join(available)}"
        )
    name, version = read_pack_identity(root)
    return PackSuite(root, name, version, path)


def resolve_suites(tools: Tools, analysis: Analysis) -> list[PackSuite]:
    """Find all suites of the analysis; none if it runs a single query instead."""
    if analysis.query_spec:
        return []
    return [resolve_suite(tools.packs, suite) for suite in analysis.suites]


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
    suites: list[PackSuite], codescanning_config: Path, output: Path
) -> Path | None:
    """Write a suite that combines `suites` with the query filters of the code scanning config.

    `codeql database analyze` with an explicit suite ignores the filters of the
    config. The filters apply to the queries of all suites. Returns `None` if
    the config has no query filters.
    """
    filters: object = read_yaml(codescanning_config).get("query-filters")
    if isinstance(filters, list) and filters:
        imports = [
            {
                "import": suite.path,
                "from": suite.pack_name,
                "version": suite.pack_version,
            }
            for suite in suites
        ]
        output.write_text(
            yaml.safe_dump([*imports, *filters], sort_keys=False), encoding="utf-8"
        )
        return output
    else:
        return None


def analyze_database(tools: Tools, analysis: Analysis, database: Path) -> Path:
    """Run the queries on a finalized database and return the SARIF file.

    All suites run in one `codeql database analyze`, so the database is
    evaluated once and the SARIF holds one run.
    """
    if analysis.query_spec:
        # A single query straight from the sources, e.g. to debug one rule.
        queries = [analysis.query_spec]
        packs = f"--additional-packs={coding_standards_root(tools.coding_standards_sources)}"
    else:
        suites = resolve_suites(tools, analysis)
        combined = query_suite(
            suites,
            analysis.codescanning_config,
            analysis.output_dir / f"{analysis.analysis_name}.qls",
        )
        queries = [str(combined)] if combined else [suite.spec for suite in suites]
        roots = dict.fromkeys(str(suite.root) for suite in suites)
        packs = f"--search-path={os.pathsep.join(roots)}"
    subprocess.run(
        [
            tools.codeql,
            "database",
            "analyze",
            "-j=0",
            database,
            *queries,
            packs,
            "--format=sarifv2.1.0",
            f"--sarif-category={analysis.analysis_name}",
            f"--output={analysis.sarif}",
        ],
        check=True,
    )
    return analysis.sarif
