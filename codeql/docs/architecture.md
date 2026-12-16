<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# Architecture

The module chooses only the version of `score_tools`. `score_tools` pins the
CodeQL bundle and the coding-standards release by version and sha256; the
module's Bazel fetches them as external repositories. `bazel run` starts the
Python CLI of `score_tools`, which

1. starts CodeQL's tracer (`codeql database init --begin-tracing`),
2. runs the traced `bazel build` of the module's targets with the module's
   toolchain: CodeQL's tracer sees Bazel's action launchers and extracts each
   compilation (see [Compilers](../README.md#compilers)),
3. finalizes the database, in a temporary directory of Bazel's output base,
4. analyses it with the suite of the pre-compiled pack and writes the SARIF,
5. applies the guideline recategorizations and writes the compliance reports
   with the coding-standards scripts.

Boxes are locations, solid arrows the steps, dotted arrows inputs and
configuration.

```mermaid
flowchart TB
    user(["Developer or CI<br/>bazel run //:codeql"])

    subgraph module["Module repository"]
        target["BUILD<br/>codeql_analysis(...)"]
        code["C/C++ sources<br/>coding-standards.yml"]
        toolchain["toolchain configs<br/>GCC · QNX · LLVM"]
    end

    subgraph tools["score_tools (bazel_dep of the module)"]
        pins["MODULE.bazel<br/>pins: version + sha256"]
        macro["defs.bzl<br/>codeql_analysis macro"]
        cli["codeql/src<br/>Python CLI"]
        lua["bazel_launchers.lua<br/>tracer configuration"]
    end

    subgraph downloads["Pinned downloads (external repositories of the module's Bazel)"]
        codeql["CodeQL bundle<br/>CLI · tracer · C++ extractor"]
        packs["coding-standards release<br/>MISRA C++ pack · scripts"]
    end

    subgraph traced["Traced bazel build (inner, local, no caches)"]
        launcher["linux-sandbox / process-wrapper"]
        compiler["compiler"]
        launcher --> compiler
    end

    subgraph outbase["Bazel output base (temporary)"]
        database[("CodeQL database<br/>or --database")]
    end

    subgraph outdir["Output directory (bazel info output_path or --output-dir)"]
        sarif[/"&lt;analysis-name&gt;.sarif"/]
        reports[/"analysis_reports/"/]
    end

    gh["GitHub Code Scanning"]

    user --> target
    macro -. used by .-> target
    pins -. fetches .-> downloads
    target -->|runs| cli
    cli -->|1 init, begin tracing| codeql
    cli -->|2 traced build| traced
    toolchain -.-> compiler
    code -.-> compiler
    lua -.-> codeql
    codeql -. "tracer sees launchers,<br/>extractor mimics compiler" .-> launcher
    codeql -->|3 finalize| database
    cli -->|4 analyze with pack| codeql
    packs -.-> codeql
    database --> codeql
    codeql --> sarif
    cli -->|5 recategorize, reports| packs
    packs --> sarif
    packs --> reports
    sarif -. upload .-> gh
```

## Inside the CLI

`codeql_analysis` creates a `py_binary` that runs `__main__.py` with the paths
of the pinned tools as arguments. `bazel run` executes it in the calling
workspace; it calls Bazel again for the traced build.

```mermaid
flowchart LR
    macro["defs.bzl<br/>codeql_analysis"] -->|tool paths| cli
    subgraph src["src/"]
        cli["cli<br/>arguments, options, phases"]
        database["database<br/>traced bazel build"]
        analysis["analysis<br/>query pack"]
        coding_standards["coding_standards<br/>recategorizations, reports"]
        sarif["sarif<br/>normalization"]
    end
    lua["bazel_launchers.lua<br/>tracer configuration"] --> database
    cli --> database --> db[(CodeQL database)]
    cli --> analysis --> out[/"SARIF"/]
    db --> analysis
    cli --> coding_standards --> reports[/"analysis_reports/"/]
    cli --> sarif
```

| Module | Responsibility |
| --- | --- |
| `cli` | Parses the arguments, resolves them into `options`, runs the phases. |
| `options` | Resolved options of a run: tools, traced build, analysis. |
| `database` | `codeql database init` with the tracer configuration, deviations, traced `bazel build`, `finalize`. |
| `analysis` | Query pack and suite, `codeql database analyze`. |
| `coding_standards` | Guideline recategorizations and compliance reports. |
| `sarif` | Canonical order of rules, artifacts, results and paths. |
| `files` | Paths and YAML, shared by the modules. |

The package is a uv workspace member for the unit tests and type checks only;
it is not published as a wheel. Whether the analysis stays a nested
`bazel run` or becomes a launcher outside Bazel is open, see the
[next steps](https://github.com/eclipse-score/tools/issues/88#issuecomment-7395490779)
of the decision record.
