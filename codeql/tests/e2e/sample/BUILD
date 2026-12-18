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

load("@rules_cc//cc:defs.bzl", "cc_binary", "cc_library")

# Production code with known MISRA C++:2023 violations, see test_e2e.py.
cc_library(
    name = "production",
    srcs = ["production.cpp"],
    hdrs = [
        "production.h",
        "status.h",
    ],
)

# Test code with violations of its own; analysed only with include_testonly.
cc_library(
    name = "test_helper",
    testonly = True,
    srcs = ["test_helper.cpp"],
    deps = [":production"],
)

# Production code that includes a header written by a build tool, which Bazel
# compiles for the machine that runs the build. All are manual, so that
# //sample/... does not select the tool as a product target.
cc_binary(
    name = "generator",
    srcs = ["generator.cpp"],
    tags = ["manual"],
)

genrule(
    name = "limit",
    outs = ["limit.h"],
    cmd = "$(execpath :generator) > $@",
    tags = ["manual"],
    tools = [":generator"],
)

cc_library(
    name = "generated",
    srcs = [
        "generated.cpp",
        "limit.h",
    ],
    tags = ["manual"],
)

# Code with a problem that one of CodeQL's own queries reports. It is manual, so
# that //sample/... does not select it: only the analysis of these queries
# builds it.
cc_library(
    name = "security",
    srcs = ["security.cpp"],
    tags = ["manual"],
)

# Not built by //sample/..., like any manual target in a wildcard pattern; its
# source does not compile.
cc_library(
    name = "manual",
    srcs = ["manual.cpp"],
    tags = ["manual"],
)
