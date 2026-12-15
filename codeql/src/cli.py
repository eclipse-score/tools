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
"""CodeQL C/C++ analysis of a traced Bazel build against coding standards.

The database is created by tracing a real `bazel build` (compiler and linker
invocations), so no compile commands have to be replayed. The queries come from
pre-compiled codeql-coding-standards release packs; deviations and guideline
recategorizations use the coding standards' own `coding-standards.yml` mechanism.
Run through the `codeql_analysis` macro (see defs.bzl).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .analysis import analyze_database
from .coding_standards import recategorize_sarif, write_analysis_report
from .database import create_database
from .extraction import ExtractionError, check_extraction
from .files import real_path
from .options import Analysis, Phase, QuerySuite, Run, Tools, TracedBuild
from .sarif import normalize_sarif


def suite_argument(spec: str) -> QuerySuite:
    """Parse a `--suite` value, with its error message for argparse."""
    try:
        return QuerySuite.parse(spec)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse and check the arguments of the macro, followed by those of `bazel run`."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    tools = parser.add_argument_group(
        "tool locations (set by the codeql_analysis macro)"
    )
    tools.add_argument("--codeql", required=True, help="CodeQL CLI launcher")
    tools.add_argument(
        "--pack",
        action="append",
        default=[],
        metavar="NAME=QLPACK",
        help="qlpack.yml of a pre-compiled query pack, by pack name (repeatable)",
    )
    tools.add_argument(
        "--process-config", required=True, help="process_coding_standards_config binary"
    )
    tools.add_argument(
        "--recategorize", required=True, help="guideline_recategorize binary"
    )
    tools.add_argument(
        "--analysis-report", required=True, help="analysis_report binary"
    )
    tools.add_argument(
        "--extra-tracing-config",
        required=True,
        help="CodeQL tracer configuration that extracts compilations from Bazel's action launchers",
    )
    tools.add_argument("--coding-standards-schema", required=True)
    tools.add_argument("--sarif-schema", required=True)
    tools.add_argument(
        "--coding-standards-sources",
        required=True,
        help="cpp/common/src/qlpack.yml of the coding-standards sources",
    )
    tools.add_argument(
        "--compilations-query",
        required=True,
        help="Query that lists the compilations of the database",
    )
    parser.add_argument(
        "--codescanning-config",
        required=True,
        help="CodeQL code scanning config (query filters)",
    )
    parser.add_argument(
        "--suite",
        action="append",
        required=True,
        type=suite_argument,
        metavar="PACK:SUITE",
        help="Query suite of a pack, e.g. cert-cpp:cert-cpp-l1 (repeatable; "
        "all suites run in one pass)",
    )
    parser.add_argument(
        "--coding-standards-config",
        help="Workspace-relative coding-standards.yml whose guideline recategorizations are applied to the SARIF",
    )
    parser.add_argument(
        "--target",
        action="extend",
        nargs="+",
        default=[],
        help="Bazel target patterns to build (repeatable, several per flag; "
        "exclusions as --target=-//pkg/...)",
    )
    parser.add_argument(
        "--build-config",
        action="append",
        default=[],
        help="Bazel --config of the traced build",
    )
    parser.add_argument(
        "--keep-going",
        action="store_true",
        help="Build with --keep_going and analyse what was built even if targets fail",
    )
    parser.add_argument(
        "--include-testonly",
        action="store_true",
        help="Build the targets as given, including testonly ones (tests, mocks, "
        "test helpers); by default only C/C++ rule targets that are not testonly",
    )
    parser.add_argument(
        "--bazel-arg",
        action="append",
        default=[],
        help="Extra flag for the traced build",
    )
    parser.add_argument(
        "--bazel",
        default="bazel",
        help="Bazel executable of the traced build (e.g. a wrapper adding startup options)",
    )
    parser.add_argument(
        "--output-dir",
        help="Directory for SARIF and reports (default: bazel info output_path)",
    )
    parser.add_argument(
        "--output-prefix", default="codeql", help="SARIF file name without extension"
    )
    parser.add_argument(
        "--sarif-category",
        help="Category of the SARIF for GitHub Code Scanning; one per toolchain "
        "or platform (default: --output-prefix)",
    )
    parser.add_argument(
        "--database",
        "--database-path",
        dest="database",
        help="Keep the CodeQL database in this directory, outside /tmp, "
        "instead of a temporary one in the Bazel output base",
    )
    parser.add_argument(
        "--phase",
        type=Phase,
        choices=list(Phase),
        default=Phase.ALL,
        help="Only create or only analyse the --database (default: both)",
    )
    parser.add_argument(
        "--query-spec",
        help="Analyse this query from the coding-standards sources instead of the pack suite",
    )
    args = parser.parse_args(argv)
    if args.phase is not Phase.ALL and not args.database:
        parser.error(f"--phase={args.phase} needs --database")
    if args.phase is not Phase.ANALYZE_DATABASE and not args.target:
        parser.error("at least one --target is required")
    return args


def bazel_info(bazel: str, workspace: Path, key: str) -> Path:
    """A directory that `bazel info` reports for the workspace, e.g. `output_path`."""
    result = subprocess.run(
        [bazel, "info", key],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=True,
    )
    return Path(result.stdout.strip())


def resolve(args: argparse.Namespace, workspace: Path, cwd: Path) -> Run:
    """Turn the arguments into the options of a run, with absolute paths.

    Paths on the command line are relative to `cwd`, where `bazel run` was called.
    """
    tools = Tools(
        codeql=real_path(args.codeql),
        packs={
            name: real_path(qlpack)
            for name, qlpack in (pack.split("=", 1) for pack in args.pack)
        },
        # Helper binaries stay inside this runfiles tree, where they find their
        # own runfiles.
        process_config=Path(os.path.abspath(args.process_config)),
        recategorize=Path(os.path.abspath(args.recategorize)),
        analysis_report=Path(os.path.abspath(args.analysis_report)),
        coding_standards_schema=real_path(args.coding_standards_schema),
        sarif_schema=real_path(args.sarif_schema),
        coding_standards_sources=real_path(args.coding_standards_sources),
        tracing_config=real_path(args.extra_tracing_config),
        compilations_query=real_path(args.compilations_query),
    )
    build = TracedBuild(
        bazel=args.bazel,
        targets=tuple(args.target),
        build_configs=tuple(args.build_config),
        bazel_args=tuple(args.bazel_arg),
        keep_going=args.keep_going,
        include_testonly=args.include_testonly,
    )
    analysis = Analysis(
        suites=tuple(dict.fromkeys(args.suite)),
        codescanning_config=real_path(args.codescanning_config),
        coding_standards_config=(
            workspace / args.coding_standards_config
            if args.coding_standards_config
            else None
        ),
        query_spec=args.query_spec,
        output_dir=(
            cwd / args.output_dir
            if args.output_dir
            else bazel_info(args.bazel, workspace, "output_path")
        ),
        output_prefix=args.output_prefix,
        sarif_category=args.sarif_category or args.output_prefix,
    )
    return Run(
        workspace=workspace,
        tools=tools,
        build=build,
        analysis=analysis,
        phase=args.phase,
        database=cwd / args.database if args.database else None,
    )


def analyse(run: Run, database: Path) -> Path:
    """Analyse a finalized database, write SARIF and reports, and return the SARIF file."""
    sarif = analyze_database(run.tools, run.analysis, database)
    if run.analysis.coding_standards_config:
        recategorize_sarif(run.tools, run.analysis.coding_standards_config, sarif)
    normalize_sarif(sarif)
    write_analysis_report(run.tools, run.analysis, database)
    return sarif


def execute(run: Run, database: Path) -> None:
    """Execute the phases of the run on a database directory.

    A new database is checked at once against the compile actions of its
    traced build: one that lacks their code is not analysed.
    """
    if run.phase is not Phase.ANALYZE_DATABASE:
        actions = create_database(
            run.tools,
            run.build,
            run.analysis.codescanning_config,
            run.workspace,
            database,
        )
        execroot = bazel_info(run.build.bazel, run.workspace, "execution_root")
        check_extraction(run.tools, run.analysis, database, actions, execroot)
    if run.phase is Phase.CREATE_DATABASE:
        print(f"CodeQL database written to {database}")
    else:
        print(f"SARIF written to {analyse(run, database)}")


def main(argv: list[str] | None = None) -> int:
    """Run the analysis as configured by the macro and the command line; 1 if a check fails."""
    args = parse_args(sys.argv[1:] if argv is None else argv)
    run = resolve(
        args,
        workspace=Path(os.environ.get("BUILD_WORKSPACE_DIRECTORY") or Path.cwd()),
        cwd=Path(os.environ.get("BUILD_WORKING_DIRECTORY") or Path.cwd()),
    )
    run.analysis.output_dir.mkdir(parents=True, exist_ok=True)
    try:
        if run.database:
            run.database.parent.mkdir(parents=True, exist_ok=True)
            execute(run, run.database)
        else:
            # Not in /tmp: Bazel's linux-sandbox gives each action a private
            # /tmp, so the traced compilations would not reach the database.
            output_base = bazel_info(run.build.bazel, run.workspace, "output_base")
            with tempfile.TemporaryDirectory(
                prefix="codeql_db_", dir=output_base
            ) as tmp:
                execute(run, Path(tmp) / "db")
    except ExtractionError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        exit_code = 1
    else:
        exit_code = 0
    return exit_code
