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
load("@rules_python//python:pip.bzl", "compile_pip_requirements")

exports_files([
    "codeql_bundle.BUILD",
    "codeql_coding_standards.BUILD",
])

# Refresh the lock with `bazel run //codeql/third_party:pip_requirements.update`.
compile_pip_requirements(
    name = "pip_requirements",
    src = "requirements.in",
    requirements_txt = "requirements_lock.txt",
    tags = ["manual"],
)

# The action of precompiled_queries (precompiled_queries.bzl).
py_binary(
    name = "precompile_queries",
    srcs = ["precompile_queries.py"],
    python_version = "3.12",
    visibility = ["//visibility:public"],
)
