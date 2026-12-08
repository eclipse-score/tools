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

- `test_codeql_analysis.py`, `test_precompile_queries.py`: unit tests, part of
  the default `uv run pytest`.
- `e2e/`: end-to-end test, a real traced Bazel build and CodeQL analysis of a
  small sample project with known violations, a `testonly` helper and a
  deviation record. Each C++ target is analysed on its own and both together.
  It needs Linux and Bazel, takes minutes and runs as its own CI job:
  `uv run pytest codeql/tests/e2e/test_e2e.py`.
