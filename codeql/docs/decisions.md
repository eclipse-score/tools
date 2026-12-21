<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# CodeQL design decisions

These pages explain why our CodeQL setup works the way it does, what else we
considered, and what the downsides are. The [architecture](architecture.md) shows
how it works today.

- [Trace the Bazel build for CodeQL extraction](decisions/traced-build.md)
- [Extract compilations from statically linked compilers](decisions/static-compilers.md)
