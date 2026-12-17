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

filegroup(
    name = "cli",
    srcs = ["codeql/codeql"],
    data = glob(["codeql/**"]),
    visibility = ["//visibility:public"],
)

# All files of `cpp-queries`, the pack with CodeQL's own C/C++ queries. The bundle
# contains it already compiled.
filegroup(
    name = "cpp_queries",
    srcs = glob(
        ["codeql/qlpacks/codeql/cpp-queries/**"],
        allow_empty = False,
    ),
    visibility = ["//visibility:public"],
)

# Only the qlpack.yml of that pack: codeql/defs.bzl passes its path to the
# analysis, and Bazel's $(rootpath) needs a label with exactly one file. The `*`
# is the directory named after the pack version. A bundle has only one version,
# but the number changes with each update of the bundle.
filegroup(
    name = "cpp_queries_qlpack",
    srcs = glob(
        ["codeql/qlpacks/codeql/cpp-queries/*/qlpack.yml"],
        allow_empty = False,
    ),
    visibility = ["//visibility:public"],
)
