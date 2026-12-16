<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# Trace the Bazel build for CodeQL extraction

## Context

CodeQL builds a C/C++ database by observing compiler invocations. Bazel can
reuse cached actions without running a compiler, so a normal incremental build
may leave source files out of the database. The analysis must observe the
compilations of the selected production targets, including their dependencies.

## Decision

Run the Bazel build under the CodeQL tracer with action caches disabled. By
default, select non-`testonly` C/C++ targets and build their dependencies.

This follows CodeQL's traced-build workflow and leaves Bazel responsible for
which actions to execute. The integration does not need to reconstruct and
replay compiler commands.

## Alternative considered

Build compilation prerequisites, export compiler commands with `bazel aquery`,
filter them and replay them under CodeQL. A prerequisite build is necessary
because `aquery` alone does not materialize generated headers, sources or
toolchains. The exported action graph can also contain actions that the build
does not execute, so the replay needs filtering.

Replay can be faster with a warm Bazel cache. In a historical baselibs comparison
of 20 runs per variant, its median was 2:37 with a warm cache and 4:18 without;
the traced build took 4:17 with a CodeQL compile cache. These measurements used
an earlier implementation and a subset of baselibs; they are not current
performance guarantees.

## Consequences

- The analysis observes the selected build's actual compilations, including
  dependencies; it does not depend on reconstructing their commands.
- The build cannot reuse action caches and may take longer, particularly when a
  normal build would be mostly cached. Reconsider replay if CI time becomes a
  significant problem.
- Compilations from dependencies, including third-party code, can be extracted.
  The CodeQL database and its SARIF report do not necessarily contain the same
  set of files.
- Selection relies on targets being marked `testonly`. Code compiled only by
  rules outside the selected C/C++ targets and their dependencies is not covered.
- CodeQL must be able to observe the compiler. The separate
  [static compiler decision](static-compilers.md) covers the S-CORE GCC.

## Further information

- [Original investigation and discussion](https://github.com/eclipse-score/tools/issues/88)
