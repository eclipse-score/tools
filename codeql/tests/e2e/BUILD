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

# The toolchain is chosen per run, with --build-config (test_e2e.py).

# Each C++ target on its own.
codeql_analysis(
    name = "codeql_production",
    targets = ["//sample:production"],
)

codeql_analysis(
    name = "codeql_test_helper",
    include_testonly = True,
    targets = ["//sample:test_helper"],
)

# Production code that needs a build tool compiled by the same build.
codeql_analysis(
    name = "codeql_generated",
    targets = ["//sample:generated"],
)

# A coding standard and CodeQL's own security queries in one analysis.
codeql_analysis(
    name = "codeql_code_scanning",
    suites = [
        "misra-cpp:misra-cpp-default",
        "cpp-queries:cpp-code-scanning",
    ],
    targets = ["//sample:security"],
)

# CodeQL's own security queries alone, without a coding standard. The test
# analyses the database of codeql_code_scanning with it, without a second build.
codeql_analysis(
    name = "codeql_code_scanning_only",
    suites = ["cpp-queries:cpp-code-scanning"],
    targets = ["//sample:security"],
)

# Both C++ targets together, the way a module analyses its production code:
# the testonly target is excluded by default.
codeql_analysis(
    name = "codeql_all",
    targets = ["//sample/..."],
)

# The production target against MISRA C++ and CERT C++ together.
codeql_analysis(
    name = "codeql_two_standards",
    suites = [
        "misra-cpp:misra-cpp-default",
        "cert-cpp:cert-cpp-default",
    ],
    targets = ["//sample:production"],
)

# Both standards with a changed configuration: filtered-queries.yml turns one rule
# off, recategorizations.yml makes one rule stricter.
codeql_analysis(
    name = "codeql_configured",
    codescanning_config = ":filtered-queries.yml",
    coding_standards_config = "recategorizations.yml",
    suites = [
        "misra-cpp:misra-cpp-default",
        "cert-cpp:cert-cpp-default",
    ],
    targets = ["//sample:production"],
)
