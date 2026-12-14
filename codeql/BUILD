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

load("@rules_python//python:defs.bzl", "py_library")

exports_files([
    "__main__.py",
    "bazel_launchers.lua",
    "config.yaml",
    "queries/ExtractedCompilations.ql",
    "queries/qlpack.yml",
])

# The runnable target is created by the `codeql_analysis` macro (defs.bzl).
py_library(
    name = "codeql",
    srcs = ["__init__.py"] + glob(["src/*.py"]),
    # Makes `codeql.src` importable from the repository root, also as an
    # external repository.
    imports = [".."],
    visibility = ["//visibility:public"],
    deps = ["@score_tools_codeql_pip//pyyaml"],
)
