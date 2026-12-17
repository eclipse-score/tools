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

CodeQL can only watch programs that are dynamically linked. The S-CORE GCC is
statically linked, so CodeQL does not see it.

We want to analyse the code with the compiler that builds the product, and we do
not want to change every toolchain for this.

## Decision

Bazel starts each of its build steps, e.g. compiling one file, through a small
helper program, the launcher. The launcher is dynamically linked, so CodeQL can
watch it. If the step is a compiler command, our CodeQL config file reads it from
the launcher and passes it to CodeQL.

CodeQL still sees dynamically linked compilers by itself.

The config file is part of `score_tools`. The toolchain of the product does not
change. The [architecture](../architecture.md) shows how it works, and the
[compiler documentation](../../README.md#compilers) lists the supported
toolchains.

## Alternatives considered

- **Wrapper script in the toolchain:** The toolchain starts the compiler through
  a shell script, which CodeQL can see. Every toolchain would have to add and
  maintain such a script.
- **Wrapper script from the project:** The project brings its own script, but
  every toolchain must offer a way to plug it in.
- **Dynamically linked GCC:** CodeQL can see it directly. But the compiler then
  needs matching libraries on every machine that builds with it.
- **Another compiler for the analysis:** CodeQL can see Clang, for example. But
  its headers and predefined macros differ from those of the product compiler,
  so it can see different code.

## Consequences

- We can analyse with the product compiler and do not change the toolchain.
- CodeQL still misses a statically linked compiler that is started by a script,
  e.g. in a `genrule` or with `rules_foreign_cc`. The launcher then only shows
  the script. The extraction check does not find this either.
- We depend on internals of Bazel and CodeQL: the command line of the launcher,
  the format of the config file, and how CodeQL skips a file that it has already
  seen. They can change with a new version. Our end-to-end tests and the tests
  with other repositories check this when we upgrade Bazel or CodeQL.
- Our config file must recognise the compiler command. A new compiler, or a new
  way for Bazel to start it, can need a change there.

## Further information

- [Original investigation and discussion](https://github.com/eclipse-score/tools/issues/99)
