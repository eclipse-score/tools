<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# Extract compilations from statically linked compilers

## Context

CodeQL's tracer is loaded into dynamically linked processes. The S-CORE GCC
is statically linked, so CodeQL cannot observe its compilations directly. The
analysis should use the product compiler and its configuration without requiring
changes to each toolchain.

## Decision

Use a CodeQL tracer configuration to observe Bazel's dynamically linked local
action launchers. It obtains compiler commands from the launchers and invokes
the CodeQL extractor for them. Dynamically linked compilers remain visible to
CodeQL's normal tracing.

The integration is owned by `score_tools` and leaves the product toolchain
unchanged. See the [architecture](../architecture.md) and
[compiler documentation](../../README.md#compilers) for the implementation and
supported toolchains.

## Alternatives considered

- **Toolchain-provided wrapper:** A dynamically linked shell wrapper makes a
  static compiler visible to the tracer. It requires the toolchain to provide
  and maintain the wrapper and covers only toolchains that implement it.
- **Caller-provided wrapper through a toolchain hook:** The caller owns the
  wrapper, but each toolchain still needs to provide the hook.
- **Dynamically linked GCC:** CodeQL can observe it directly, but rebuilding the
  compiler changes the host library requirements for every build using it.
- **Analyse with a different compiler:** A dynamically linked compiler such as
  Clang can produce a database, but its headers, predefined macros and
  compilation behavior can differ from the product compiler.

## Consequences

- The product compiler can be analysed without modifying the toolchain.
- The approach depends on local Bazel launcher command lines and CodeQL tracer
  interfaces, including the extractor's handling of duplicate compilations.
  These interfaces can change; end-to-end and downstream tests check supported
  combinations when Bazel or CodeQL is upgraded.
- Compiler commands must be recognizable by the tracer configuration. A new
  compiler or execution strategy may require an adaptation and verification.

## Further information

- [Original investigation and discussion](https://github.com/eclipse-score/tools/issues/99)
