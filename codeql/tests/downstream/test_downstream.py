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
"""Downstream regression test of `codeql_analysis`: analyses of real S-CORE
modules, each pinned to a commit, compared with a baseline of their findings
per toolchain.

See README.md in the parent directory for how to run it, update the
baselines and size the tolerance.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import warnings
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="codeql_analysis targets are Linux only"
)

TOOLS = Path(__file__).resolve().parents[3]
DOWNSTREAM = Path(__file__).resolve().parent
BASELINES = DOWNSTREAM / "baselines"
# The checkouts of the modules. Their place stays the same between runs, so
# that Bazel reuses their output bases. Git and Bazel ignore it.
CHECKOUTS = DOWNSTREAM / "modules"
# The package of the analysis target that the test adds to each module.
PACKAGE = "codeql_downstream"
# Set to 1 to rewrite the baselines with the findings of the run.
UPDATE_BASELINE = "CODEQL_UPDATE_BASELINE"
# The GitHub repository (`<owner>/<name>`) and the analysed commit (a full SHA)
# of each module. Update the pins together with the corresponding baselines;
# .github/workflows/codeql-downstream-update.yml does this weekly.
PINS: dict[str, dict[str, str]] = json.loads((DOWNSTREAM / "pins.json").read_text())

QNX_LICENSE = Path("/opt/score_qnx/license/licenses")
# The LLVM toolchains of baselibs and persistency use the C++ standard library
# of the host's newest GCC, and the findings depend on its headers. The build
# pins those of GCC 13, the default of Ubuntu 24.04; GitHub's runner image
# also has newer ones.
HOST_GCC_13 = (
    Path("/usr/lib/gcc/x86_64-linux-gnu/13"),
    Path("/usr/include/c++/13"),
)
PIN_HOST_GCC_13 = (
    f"--copt=--gcc-install-dir={HOST_GCC_13[0]}",
    f"--linkopt=--gcc-install-dir={HOST_GCC_13[0]}",
)


class Toolchain(StrEnum):
    """The toolchains that each module is analysed with; the CI matrix uses
    the same names."""

    SCORE_GCC_12 = "score-gcc-12-x86_64"
    QNX = "qnx-x86_64"
    LLVM = "llvm"


# The compilers that the extraction report may list per toolchain, as the
# extractor mimicked them: the S-CORE GCC as its driver, QNX as the compiler
# proper that qcc/q++ start, LLVM as its wrapper script or the clang inside it.
# A build that falls back to another toolchain lists other compilers.
COMPILERS = {
    Toolchain.SCORE_GCC_12: r"_toolchain_pkg/bin/x86_64-unknown-linux-gnu-g(cc|\+\+)$",
    Toolchain.QNX: r"/x86_64-pc-nto-qnx[^/]+/[^/]+/cc1(plus)?$",
    Toolchain.LLVM: r"(/cc_wrapper\.sh|/clang-[0-9]+)$",
}


@dataclass(frozen=True)
class Build:
    """How a module is built with one toolchain, and how far its findings may
    differ from the baseline between identical runs."""

    toolchain: Toolchain
    build_configs: tuple[str, ...] = ()
    # Flags of the traced build for what the module has no config for.
    bazel_args: tuple[str, ...] = ()
    # Without these paths on the host, the test skips the build, or fails on CI.
    host_paths: tuple[Path, ...] = ()
    # Number of baseline lines, added plus removed, by which a run may differ
    # from the baseline without failing. Sized from repeated identical runs,
    # see README.md.
    tolerance: int = 2


@dataclass(frozen=True)
class Module:
    """An S-CORE module and how it is analysed; its repository and commit are in `PINS`."""

    # Name of the module and prefix of its baseline files.
    name: str
    # Bazel target patterns of the analysis: production code that builds with
    # every toolchain in a few minutes.
    targets: tuple[str, ...]
    builds: tuple[Build, ...]


MODULES = (
    Module(
        name="baselibs",
        targets=("//score/result/...", "//score/concurrency/..."),
        builds=(
            Build(
                Toolchain.SCORE_GCC_12,
                build_configs=("score-linux-x86_64",),
                tolerance=3,
            ),
            Build(
                Toolchain.QNX,
                build_configs=("score-qnx-x86_64-sdp_8.0.5",),
                host_paths=(QNX_LICENSE,),
            ),
            # baselibs uses its LLVM toolchain only for coverage
            # (`coverage:llvm_cov`); these are the build flags of that config.
            Build(
                Toolchain.LLVM,
                bazel_args=(
                    "--platforms=@score_bazel_platforms//:x86_64-linux-gcc_12.2.0-posix",
                    "--extra_toolchains=@llvm_toolchain//:cc-toolchain-x86_64-linux",
                    "--features=-strict_warnings",
                    "--features=-warnings_as_errors",
                    *PIN_HOST_GCC_13,
                ),
                host_paths=HOST_GCC_13,
                tolerance=3,
            ),
        ),
    ),
    Module(
        name="communication",
        targets=("//score/memory/...", "//score/message_passing/..."),
        builds=(
            Build(
                Toolchain.SCORE_GCC_12,
                build_configs=("linux_x64_gcc_12",),
                tolerance=62,
            ),
            # communication downloads the QNX SDP 8.0.4 from qnx.com, whose q++
            # is a symbolic link to qcc.
            Build(
                Toolchain.QNX,
                build_configs=("qnx_x86_64",),
                host_paths=(QNX_LICENSE,),
                tolerance=39,
            ),
            # communication uses its LLVM toolchain, with a Ubuntu 24.04
            # sysroot, only for coverage and the sanitizers; this is their
            # toolchain flag.
            Build(
                Toolchain.LLVM,
                bazel_args=(
                    "--extra_toolchains=@llvm_toolchain//:cc-toolchain-x86_64-linux",
                ),
                tolerance=83,
            ),
        ),
    ),
    Module(
        name="persistency",
        targets=("//score/...",),
        builds=(
            Build(Toolchain.SCORE_GCC_12, build_configs=("score-linux-x86_64",)),
            # persistency's QNX toolchain is the SDP 8.0.5.
            Build(
                Toolchain.QNX,
                build_configs=("score-qnx-x86_64",),
                host_paths=(QNX_LICENSE,),
            ),
            # persistency has an LLVM config for CodeQL.
            Build(
                Toolchain.LLVM,
                build_configs=("codeql",),
                bazel_args=PIN_HOST_GCC_13,
                host_paths=HOST_GCC_13,
                tolerance=24,
            ),
        ),
    ),
)


def isolated_environment() -> dict[str, str]:
    """The environment without the variables that select a Git repository.

    A Git hook or wrapper can set GIT_DIR and the like, which would point Git,
    also Bazel's, at its repository instead of the module's.
    """
    repository_variables = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    return {
        name: value
        for name, value in os.environ.items()
        if name not in repository_variables
    }


def checkout(module: Module, workspace: Path, environment: dict[str, str]) -> None:
    """Checks out the pinned commit of the module and adds the analysis.

    Discards the changes of an earlier run. The module uses this checkout of
    score_tools and gets a `codeql_analysis` target in the package `PACKAGE`.
    """
    workspace.mkdir(parents=True, exist_ok=True)

    def git(*arguments: str) -> None:
        """Runs Git in the checkout."""
        subprocess.run(["git", *arguments], cwd=workspace, env=environment, check=True)

    git("init", "--quiet")
    git(
        "fetch",
        "--quiet",
        "--depth=1",
        f"https://github.com/{PINS[module.name]['repository']}.git",
        PINS[module.name]["commit"],
    )
    git("checkout", "--quiet", "--force", "FETCH_HEAD")
    git("clean", "--quiet", "-d", "--force", "-x")

    module_bazel = workspace / "MODULE.bazel"
    # Some modules already depend on a release of score_tools.
    if re.search(r'bazel_dep\(\s*name\s*=\s*"score_tools"', module_bazel.read_text()):
        dependency = ""
    else:
        dependency = 'bazel_dep(name = "score_tools", dev_dependency = True)\n'
    with module_bazel.open("a") as file:
        file.write(
            f"""
{dependency}local_path_override(
    module_name = "score_tools",
    path = "{TOOLS}",
)
"""
        )
    (workspace / PACKAGE).mkdir()
    (workspace / PACKAGE / "BUILD").write_text(
        f"""load("@score_tools//codeql:defs.bzl", "codeql_analysis")

codeql_analysis(
    name = "codeql",
    targets = {json.dumps(module.targets)},
)
"""
    )


def bazel_executable() -> str:
    """Bazelisk, or else Bazel, from PATH."""
    bazel = shutil.which("bazelisk") or shutil.which("bazel")
    if bazel is None:
        pytest.fail("Bazel (bazelisk) is required for the downstream test")
    else:
        return bazel


def analyse(
    build: Build, workspace: Path, output_dir: Path, environment: dict[str, str]
) -> None:
    """Runs the analysis of the checked out module with the toolchain of `build`."""
    bazel = bazel_executable()
    subprocess.run(
        [
            bazel,
            "run",
            # The appended score_tools dependency changes the module graph.
            "--lockfile_mode=update",
            f"//{PACKAGE}:codeql",
            "--",
            f"--output-dir={output_dir}",
            # The traced build uses the same Bazel executable as this run.
            f"--bazel={bazel}",
            *(f"--build-config={config}" for config in build.build_configs),
            *(f"--bazel-arg={argument}" for argument in build.bazel_args),
        ],
        cwd=workspace,
        env=environment,
        check=True,
    )


def read_findings(sarif: Path) -> list[str]:
    """The results of the SARIF file as baseline lines, sorted.

    A line is `<rule id>  <path>:<line>:<column>`. When CodeQL merges several
    alerts of a rule at one location into one result, it gets the suffix
    `  (<n> alerts)`. The messages are left out: those of merged results
    link to headers, and which alerts a header contributes varies between
    runs (see the tolerance).
    """
    findings = []
    for run in json.loads(sarif.read_text())["runs"]:
        for result in run["results"]:
            location = (result.get("locations") or [{}])[0].get("physicalLocation", {})
            region = location.get("region", {})
            place = ":".join(
                str(part)
                for part in (
                    location.get("artifactLocation", {}).get("uri", ""),
                    region.get("startLine", 0),
                    region.get("startColumn", 0),
                )
            )
            finding = f"{result['ruleId']}  {place}"
            # A merged result has one message line per alert.
            alerts = len(result["message"]["text"].splitlines())
            findings.append(f"{finding}  ({alerts} alerts)" if alerts > 1 else finding)
    return sorted(findings)


def diff(baseline: list[str], findings: list[str]) -> list[str]:
    """The lines that differ: `+` for new findings, `-` for findings that are
    no longer reported."""
    actual, wanted = Counter(findings), Counter(baseline)
    return [f"+ {line}" for line in sorted((actual - wanted).elements())] + [
        f"- {line}" for line in sorted((wanted - actual).elements())
    ]


@pytest.mark.parametrize(
    ("module", "build"),
    [(module, build) for module in MODULES for build in module.builds],
    ids=[
        f"{module.name}-{build.toolchain}"
        for module in MODULES
        for build in module.builds
    ],
)
def test_findings_match_the_baseline(module: Module, build: Build, tmp_path: Path):
    """
    Given an S-CORE module, pinned to a commit, and a toolchain
    When the module is analysed with that toolchain
    Then the extraction reports no error
    And only the compilers of the toolchain were extracted
    And the findings differ from the baseline by no more than the tolerance
    """
    import fcntl  # Linux only, like the test

    # Given
    missing = [str(path) for path in build.host_paths if not path.exists()]
    if missing and os.environ.get("CI"):
        # On CI, a skip would pass the job without an analysis.
        pytest.fail(f"the build needs {', '.join(missing)}")
    elif missing:
        pytest.skip(f"the build needs {', '.join(missing)}")
    workspace = CHECKOUTS / module.name
    output_dir = tmp_path / "output"
    baseline = BASELINES / f"{module.name}-{build.toolchain}.txt"

    # When
    CHECKOUTS.mkdir(exist_ok=True)
    # Another run of the same module would reset the checkout under this one.
    with (CHECKOUTS / f"{module.name}.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        environment = isolated_environment()
        checkout(module, workspace, environment)
        analyse(build, workspace, output_dir, environment)
    findings = read_findings(output_dir / "codeql.sarif")
    integrity_report = (
        output_dir / "analysis_reports" / "codeql" / "database_integrity_report.md"
    ).read_text()
    extraction = json.loads(
        (output_dir / "analysis_reports" / "codeql.extraction.json").read_text()
    )
    compilers = [compiler["path"] for compiler in extraction["compilers"]]

    # Then
    assert re.search(r"^ - 0 errors reported$", integrity_report, re.MULTILINE)
    assert compilers
    assert all(re.search(COMPILERS[build.toolchain], path) for path in compilers), (
        f"not only {build.toolchain} compilers: {compilers}"
    )
    # A baseline is only rewritten from a valid run.
    if os.environ.get(UPDATE_BASELINE) == "1":
        baseline.write_text("".join(f"{finding}\n" for finding in findings))
    differences = diff(baseline.read_text().splitlines(), findings)
    report = (
        f"{len(differences)} lines differ from {baseline.name}"
        f" (tolerance {build.tolerance}):\n" + "\n".join(differences)
    )
    if differences:
        warnings.warn(report, stacklevel=1)
    assert len(differences) <= build.tolerance, report
