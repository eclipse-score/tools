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

"""Measure Communication findings and Bazel compile order in an isolated CI job."""

import argparse
from collections import Counter
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import time

EXPERIMENTS = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "codeql_downstream", EXPERIMENTS.parent / "test_downstream.py"
)
assert SPEC is not None and SPEC.loader is not None
downstream = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = downstream
SPEC.loader.exec_module(downstream)


def compile_order(profile: Path) -> list[dict]:
    """Record action timings and source paths from Communication only."""
    events = json.loads(profile.read_text())["traceEvents"]
    actions = []
    for event in events:
        name = event["name"]
        if event.get("ph") != "X" or not name.startswith("Compiling score/"):
            continue
        actions.append(
            {
                "file": name.removeprefix("Compiling "),
                "start_us": event["ts"],
                "duration_us": event["dur"],
            }
        )
    return sorted(actions, key=lambda action: action["start_us"])


def measure(
    variant: str, parallelism: str, output: Path, database: Path | None
) -> None:
    module = next(
        module for module in downstream.MODULES if module.name == "communication"
    )
    is_qnx = variant.startswith("qnx")
    toolchain = downstream.Toolchain.QNX if is_qnx else downstream.Toolchain.LLVM
    build = next(build for build in module.builds if build.toolchain == toolchain)
    workspace = downstream.CHECKOUTS / module.name
    environment = downstream.isolated_environment()
    if database is not None:
        environment["COMMUNICATION_MEASUREMENT_DATABASE"] = str(database.resolve())
    downstream.checkout(module, workspace, environment)

    baseline = downstream.BASELINES / f"communication-{toolchain}.txt"
    if variant == "qnx-805":
        subprocess.run(
            ["git", "apply", str(EXPERIMENTS / "communication-qnx-8.0.5.patch")],
            cwd=workspace,
            env=environment,
            check=True,
        )
        build = replace(build, bazel_args=(*build.bazel_args, "--lockfile_mode=update"))
        baseline = EXPERIMENTS / "communication-qnx-8.0.5.txt"

    profile = output.parent / "bazel-profile.json"
    flags = (*build.bazel_args, f"--profile={profile}", "--noslim_profile")
    if parallelism == "serial":
        flags = (*flags, "--jobs=1")
    build = replace(build, bazel_args=flags)

    start = time.monotonic()
    analysis = output.parent / "analysis"
    downstream.analyse(build, workspace, analysis, environment)
    elapsed = round(time.monotonic() - start, 1)
    report = analysis / "analysis_reports/codeql/database_integrity_report.md"
    summary = re.search(r"^ - (\d+) errors reported$", report.read_text(), re.MULTILINE)
    assert summary is not None
    findings = downstream.read_findings(analysis / "codeql.sarif")
    differences = downstream.diff(baseline.read_text().splitlines(), findings)
    filtered = [line for line in findings if "  score/" in line]
    result = {
        "variant": variant,
        "parallelism": parallelism,
        "seconds": elapsed,
        "errors": int(summary.group(1)),
        "total_findings": len(findings),
        "total_differences": len(differences),
        "differences_by_rule": dict(Counter(line.split()[1] for line in differences)),
        "first_party_findings": filtered,
        "compile_order": compile_order(profile) if profile.exists() else [],
    }
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                key: value
                for key, value in result.items()
                if key not in ("first_party_findings", "compile_order")
            },
            indent=2,
        )
    )
    assert result["errors"] == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--variant", choices=("llvm", "qnx-804", "qnx-805"), required=True
    )
    parser.add_argument("--parallelism", choices=("default", "serial"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    measure(args.variant, args.parallelism, args.output, args.database)
