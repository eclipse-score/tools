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
"""Options of one analysis run, resolved by the CLI from its arguments."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class Phase(StrEnum):
    """Which half of the run to execute."""

    CREATE_DATABASE = "create-database"
    ANALYZE_DATABASE = "analyze-database"
    ALL = "all"


@dataclass(frozen=True)
class Tools:
    """Tools and data that the `codeql_analysis` macro passes in, as absolute paths."""

    codeql: Path
    # `qlpack.yml` of each pre-compiled query pack that a suite uses, by pack name.
    packs: dict[str, Path]
    process_config: Path
    recategorize: Path
    analysis_report: Path
    coding_standards_schema: Path
    sarif_schema: Path
    # `cpp/common/src/qlpack.yml` of the coding-standards sources, for `query_spec`.
    coding_standards_sources: Path
    # Tracer configuration that extracts the compilations behind Bazel's launchers.
    tracing_config: Path
    # Query that lists the compilations of a database.
    compilations_query: Path


@dataclass(frozen=True)
class TracedBuild:
    """The `bazel build` that CodeQL traces to create the database."""

    # Bazel executable, e.g. a wrapper that adds startup options.
    bazel: str
    # Target patterns; exclusions start with `-`.
    targets: tuple[str, ...]
    build_configs: tuple[str, ...]
    bazel_args: tuple[str, ...]
    keep_going: bool
    # Build the targets as given; otherwise only the C/C++ targets that are not `testonly`.
    include_testonly: bool


@dataclass(frozen=True)
class QuerySuite:
    """A suite of a pre-compiled coding-standards pack, written `<pack>:<suite>`."""

    # Pack name, e.g. `misra-cpp`.
    pack: str
    # Suite file in the pack's `codeql-suites/`, without `.qls`, e.g. `misra-cpp-default`.
    name: str

    @classmethod
    def parse(cls, spec: str) -> QuerySuite:
        """Parse `<pack>:<suite>`, e.g. `cert-cpp:cert-cpp-l1`."""
        pack, separator, name = spec.partition(":")
        if not (pack and separator and name):
            raise ValueError(f"Query suite '{spec}' is not of the form <pack>:<suite>")
        return cls(pack, name)

    def __str__(self) -> str:
        return f"{self.pack}:{self.name}"


@dataclass(frozen=True)
class Analysis:
    """How the database is analysed and where the results go."""

    # Suites that are run together, in one pass over the database.
    suites: tuple[QuerySuite, ...]
    codescanning_config: Path
    # Its guideline recategorizations are applied to the SARIF.
    coding_standards_config: Path | None
    # A single query from the coding-standards sources instead of the suites, e.g. to debug one rule.
    query_spec: str | None
    output_dir: Path
    # File name of the SARIF without extension.
    output_prefix: str
    # Category of the SARIF for GitHub Code Scanning, one per toolchain or
    # platform, so that their alerts do not replace each other.
    sarif_category: str

    @property
    def sarif(self) -> Path:
        """The SARIF file of this analysis."""
        return self.output_dir / f"{self.output_prefix}.sarif"

    @property
    def extraction_report(self) -> Path:
        """The report of the extraction check, next to the compliance reports."""
        return (
            self.output_dir
            / "analysis_reports"
            / f"{self.output_prefix}.extraction.json"
        )


@dataclass(frozen=True)
class Run:
    """Everything one run needs."""

    workspace: Path
    tools: Tools
    build: TracedBuild
    analysis: Analysis
    phase: Phase
    # A kept database; `None` for a temporary one.
    database: Path | None
