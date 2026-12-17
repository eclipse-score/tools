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

CodeQL watches the compiler and stores the code that it sees in a database. The
rules then run on this database.

Bazel does not start the compiler if it already has the result in its cache.
CodeQL then sees nothing, and the file is missing from the database. But we need
all selected production code in the database, including its dependencies.

## Decision

Run a real Bazel build while CodeQL watches, with Bazel's caches turned off. By
default, build those of the selected targets that are C/C++ and not `testonly`,
and their dependencies. The project selects them with `targets`, e.g.
`//score/...`.

This is how CodeQL is meant to be used. Bazel decides what to compile, and we do
not have to rebuild the compiler commands ourselves.

## Alternative considered

Ask Bazel for the compiler commands with `bazel aquery` and run them again while
CodeQL watches. This has two problems:

- It still needs a build first, because `aquery` does not create generated files
  and does not prepare the toolchain.
- The list can also contain commands that the build never runs. We would have to
  filter them out.

It can be faster if Bazel's cache is already filled. We compared both on
baselibs, with 20 runs each:

| Variant | Median time (min:s) |
| --- | --- |
| Run the commands again, filled cache | 2:37 |
| Run the commands again, empty cache | 4:18 |
| Real build, with a CodeQL compile cache | 4:17 |

We measured this with an older version and only a part of baselibs, so today's
times can differ.

## Consequences

- CodeQL sees the real compiler commands of the product code, including
  dependencies. It does not see build tools, e.g. code generators.
- The build cannot use Bazel's caches, so it can take longer than a normal
  build. If CI time becomes a real problem, we should look at the alternative
  again.
- The database can also contain third-party code from dependencies. The SARIF
  report does not always cover the same files as the database.
- Test code is only left out if its targets are marked `testonly`.
- Code is not analysed if it is compiled only by other rules, outside the
  selected C/C++ targets and their dependencies.
- CodeQL must be able to see the compiler. For the S-CORE GCC this needs extra
  work and has limits, see [static compilers](static-compilers.md).

## Further information

- [Original investigation and discussion](https://github.com/eclipse-score/tools/issues/88)
