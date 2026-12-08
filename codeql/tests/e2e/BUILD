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

load("@score_tools//codeql:defs.bzl", "codeql_analysis")

# Bazel's default linux-sandbox gives each action a private /tmp, where the
# database is created by default: no compilation reaches it and the run succeeds
# without findings.
_BAZEL_ARGS = ["--spawn_strategy=processwrapper-sandbox"]

# Each C++ target on its own.
codeql_analysis(
    name = "codeql_production",
    bazel_args = _BAZEL_ARGS,
    targets = ["//sample:production"],
)

codeql_analysis(
    name = "codeql_test_helper",
    bazel_args = _BAZEL_ARGS,
    include_testonly = True,
    targets = ["//sample:test_helper"],
)

# Both C++ targets together, the way a module analyses its production code:
# the testonly target is excluded by default.
codeql_analysis(
    name = "codeql_all",
    bazel_args = _BAZEL_ARGS,
    targets = ["//sample/..."],
)
