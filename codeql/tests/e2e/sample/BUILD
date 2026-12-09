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

load("@rules_cc//cc:defs.bzl", "cc_library")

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

# Not built by //sample/..., like any manual target in a wildcard pattern; its
# source does not compile.
cc_library(
    name = "manual",
    srcs = ["manual.cpp"],
    tags = ["manual"],
)
