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
"""Macro for a runnable CodeQL C/C++ analysis of a traced Bazel build."""

load("@rules_python//python:defs.bzl", "py_binary")

_CODEQL = Label("@codeql_bundle//:cli")
# The query packs that `suites` can name. A pack is a collection of CodeQL
# queries, here already compiled. Each entry has two labels: all files of the
# pack, and its qlpack.yml, the file with the full name and the version.
# - `cpp-queries` has CodeQL's own queries and is part of the CodeQL bundle.
# - The other packs come from the coding-standards release, one per C++ standard.
#   The release also has packs for C. They are left out, because the compliance
#   reports would show their rules as C++ rules, see
#   https://github.com/eclipse-score/tools/issues/118.
_PACKS = {
    "autosar-cpp": (Label("@codeql_autosar_cpp_pack//:pack"), Label("@codeql_autosar_cpp_pack//:pack/qlpack.yml")),
    "cert-cpp": (Label("@codeql_cert_cpp_pack//:pack"), Label("@codeql_cert_cpp_pack//:pack/qlpack.yml")),
    "cpp-queries": (Label("@codeql_bundle//:cpp_queries"), Label("@codeql_bundle//:cpp_queries_qlpack")),
    "misra-cpp": (Label("@codeql_misra_cpp_pack//:pack"), Label("@codeql_misra_cpp_pack//:pack/qlpack.yml")),
}
_PROCESS_CONFIG = Label("@codeql_coding_standards//:process_coding_standards_config")
_RECATEGORIZE = Label("@codeql_coding_standards//:guideline_recategorize")
_ANALYSIS_REPORT = Label("@codeql_coding_standards//:analysis_report")
_CODING_STANDARDS_SCHEMA = Label("@codeql_coding_standards//:schemas/coding-standards-schema-1.0.0.json")
_SARIF_SCHEMA = Label("@codeql_coding_standards//:schemas/sarif-schema-2.1.0.json")
_CODING_STANDARDS_SOURCES = Label("@codeql_coding_standards//:cpp/common/src/qlpack.yml")
_MAIN = Label("//codeql:__main__.py")
_LIBRARY = Label("//codeql")
_TRACING_CONFIG = Label("//codeql:bazel_launchers.lua")
_DIAGNOSTIC_PACK = Label("//codeql:diagnostic_pack")
_DEFAULT_CODESCANNING_CONFIG = Label("//codeql:config.yaml")
_LINUX = Label("@platforms//os:linux")

def codeql_analysis(
        name,
        targets,
        build_configs = [],
        bazel_args = [],
        include_testonly = False,
        keep_going = False,
        suites = ["misra-cpp:misra-cpp-default"],
        coding_standards_config = None,
        codescanning_config = None,
        visibility = None,
        **kwargs):
    """Defines `bazel run`-able CodeQL analysis of `targets`.

    The run traces `bazel build <targets>` in the calling workspace (no caches,
    so CodeQL sees every compile action), analyses the database
    with pre-compiled query packs and writes
    `<analysis-name>.sarif` plus the coding standards' compliance reports
    (`analysis_reports/<analysis-name>/`).

    Args:
        name: Name of the runnable target.
        targets: Bazel target patterns to build and analyse.
        build_configs: Bazel `--config` values of the traced build, e.g. the
            toolchain that builds the product (see "Compilers" in the README).
        bazel_args: Further flags for the traced build.
        include_testonly: Build `targets` as given, including `testonly` targets
            (tests, mocks, test helpers). By default, only the C/C++ (`cc_*`)
            targets of `targets` that are not `testonly` are built, resolved
            with `bazel query`: test code is not production code.
        keep_going: Build with `--keep_going` and analyse what was built even
            if some targets fail; the database integrity report shows the result.
        suites: Query suites as `<pack>:<suite>`, e.g. `"cert-cpp:cert-cpp-l1"`,
            run together on one database. Packs: autosar-cpp, cert-cpp,
            cpp-queries, misra-cpp; a suite is a file of the pack's
            `codeql-suites/`, without `.qls` (see "Rule sets" in the README).
        coding_standards_config: Workspace-relative path of the
            `coding-standards.yml` whose guideline recategorizations are applied
            to the SARIF. Deviations are picked up from every
            `coding-standards.yml` in the workspace regardless.
        codescanning_config: Label of a CodeQL code scanning config; its
            `query-filters` apply to the queries of all suites. Defaults to excluding
            `exclude-from-incremental` queries.
        visibility: Visibility of the target.
        **kwargs: Passed to the underlying py_binary.

    Command line arguments of `bazel run` are appended, e.g. `--output-dir`,
    `--analysis-name`, `--database`, `--phase`, `--query-spec` or further
    `--target`/`--build-config`.
    """
    if not suites:
        fail("suites must name at least one query suite")
    packs = []
    for suite in suites:
        pack, separator, suite_name = suite.partition(":")
        if not separator or not suite_name or pack not in _PACKS:
            fail("Query suite '{}' is not of the form <pack>:<suite> with a pack of: {}".format(suite, ", ".join(_PACKS)))
        if pack not in packs:
            packs.append(pack)
    codescanning_config = codescanning_config or _DEFAULT_CODESCANNING_CONFIG

    # $(rootpath) is relative to the working directory of `bazel run` (the runfiles tree).
    args = [
        "--codeql=$(rootpath {})".format(_CODEQL),
        "--process-config=$(rootpath {})".format(_PROCESS_CONFIG),
        "--recategorize=$(rootpath {})".format(_RECATEGORIZE),
        "--analysis-report=$(rootpath {})".format(_ANALYSIS_REPORT),
        "--coding-standards-schema=$(rootpath {})".format(_CODING_STANDARDS_SCHEMA),
        "--sarif-schema=$(rootpath {})".format(_SARIF_SCHEMA),
        "--coding-standards-sources=$(rootpath {})".format(_CODING_STANDARDS_SOURCES),
        "--codescanning-config=$(rootpath {})".format(codescanning_config),
        "--extra-tracing-config=$(rootpath {})".format(_TRACING_CONFIG),
        "--compilations-query=$(rootpath {})/ExtractedCompilations.ql".format(_DIAGNOSTIC_PACK),
    ]
    args += ["--pack={}=$(rootpath {})".format(pack, _PACKS[pack][1]) for pack in packs]
    args += ["--suite={}".format(suite) for suite in suites]
    if coding_standards_config:
        args.append("--coding-standards-config={}".format(coding_standards_config))
    if include_testonly:
        args.append("--include-testonly")
    if keep_going:
        args.append("--keep-going")
    args += ["--target={}".format(target) for target in targets]
    args += ["--build-config={}".format(config) for config in build_configs]
    args += ["--bazel-arg={}".format(arg) for arg in bazel_args]

    py_binary(
        name = name,
        srcs = [_MAIN],
        main = _MAIN,
        python_version = "3.12",
        args = args,
        data = [
            _CODEQL,
            _PROCESS_CONFIG,
            _RECATEGORIZE,
            _ANALYSIS_REPORT,
            _CODING_STANDARDS_SCHEMA,
            _SARIF_SCHEMA,
            _CODING_STANDARDS_SOURCES,
            codescanning_config,
            _TRACING_CONFIG,
            _DIAGNOSTIC_PACK,
        ] + [file for pack in packs for file in _PACKS[pack]],
        tags = ["local", "manual"],
        target_compatible_with = [_LINUX],
        visibility = visibility,
        deps = [_LIBRARY] + kwargs.pop("deps", []),
        **kwargs
    )
