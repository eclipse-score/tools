<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# Tests of the CodeQL analysis

- `test_codeql_analysis.py`: unit tests, part of the default `uv run pytest`.
- `e2e/`: end-to-end test, a real traced Bazel build and CodeQL analysis of a
  small sample project with known violations, a `testonly` helper and a
  deviation record. Each C++ target is analysed on its own and both together,
  with every toolchain in `TOOLCHAINS`: the S-CORE GCC 12 and 15 for x86_64
  and aarch64, and LLVM. Each toolchain is a config in `e2e/.bazelrc`.
  It needs Linux and Bazel and takes minutes per toolchain. CI runs one job per
  toolchain; run one locally with
  `uv run pytest codeql/tests/e2e/test_e2e.py -k score-gcc-12-x86_64`.
  To add a toolchain, add its config, its `TOOLCHAINS` entry and its entry in
  the CI matrix (`.github/workflows/tests.yml`).
