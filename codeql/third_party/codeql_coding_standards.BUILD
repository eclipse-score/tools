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
load("@rules_python//python:defs.bzl", "py_binary")
load("@score_tools//codeql/third_party:precompiled_queries.bzl", "precompiled_queries")
load("@score_tools_codeql_pip//:requirements.bzl", "requirement")

exports_files([
    "cpp/common/src/qlpack.yml",
    "schemas/coding-standards-schema-1.0.0.json",
    "schemas/sarif-schema-2.1.0.json",
])

py_binary(
    name = "process_coding_standards_config",
    srcs = ["scripts/configuration/process_coding_standards_config.py"],
    python_version = "3.12",
    visibility = ["//visibility:public"],
    deps = [requirement("pyyaml")],
)

py_binary(
    name = "guideline_recategorize",
    srcs = ["scripts/guideline_recategorization/recategorize.py"],
    data = [
        "schemas/coding-standards-schema-1.0.0.json",
        "schemas/sarif-schema-2.1.0.json",
    ],
    main = "scripts/guideline_recategorization/recategorize.py",
    python_version = "3.12",
    visibility = ["//visibility:public"],
    deps = [
        requirement("jsonpath-ng"),
        requirement("jsonpatch"),
        requirement("jsonpointer"),
        requirement("jsonschema"),
        requirement("pyyaml"),
    ],
)

# The queries that analysis_report runs from the sources. The build compiles
# them once and caches the result, so report generation does not compile them.
# Their library dependencies are vendored in the pre-compiled MISRA C++ pack.
precompiled_queries(
    name = "report_queries",
    srcs = glob([
        "cpp/common/src/**",
        "cpp/report/src/**",
    ]),
    codeql = "@codeql_bundle//:cli",
    # The pinned CodeQL bundle is for Linux x86-64 only.
    exec_compatible_with = [
        "@platforms//cpu:x86_64",
        "@platforms//os:linux",
    ],
    libraries = "@codeql_misra_cpp_pack//:pack",
    libraries_qlpack = "@codeql_misra_cpp_pack//:pack/qlpack.yml",
    queries = [
        "cpp/common/src/codingstandards/cpp/deviations/InvalidDeviationPermits.ql",
        "cpp/common/src/codingstandards/cpp/deviations/InvalidDeviationRecords.ql",
        "cpp/common/src/codingstandards/cpp/deviations/ListDeviationPermits.ql",
        "cpp/common/src/codingstandards/cpp/deviations/ListDeviationRecords.ql",
        "cpp/common/src/codingstandards/cpp/guideline_recategorizations/InvalidGuidelineRecategorizations.ql",
        "cpp/common/src/codingstandards/cpp/guideline_recategorizations/ListGuidelineRecategorizations.ql",
        "cpp/report/src/Diagnostics/ExtractionErrors.ql",
        "cpp/report/src/Diagnostics/SuccessfullyExtractedFiles.ql",
    ],
)

py_binary(
    name = "analysis_report",
    srcs = [
        "scripts/reports/analysis_report.py",
        "scripts/reports/codeqlvalidation.py",
        "scripts/reports/deviations.py",
        "scripts/reports/diagnostics.py",
        "scripts/reports/error.py",
        "scripts/reports/guideline_recategorizations.py",
        "scripts/reports/utils.py",
        "scripts/shared/codeql.py",
    ],
    data = [
        "supported_codeql_configs.json",
        ":report_queries",
    ] + glob(["cpp/**"]),
    imports = [
        "scripts/reports",
        "scripts/shared",
    ],
    python_version = "3.12",
    visibility = ["//visibility:public"],
    deps = [requirement("pyyaml")],
)
