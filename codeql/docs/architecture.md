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
4. checks that CodeQL reported no errors and that the C/C++ files of Bazel's own
   compile steps (`CppCompile`) are in the database,
5. analyses the database with the selected suites of the pre-compiled packs and
   writes the SARIF,
6. applies the guideline recategorizations and writes the compliance reports
   with the coding-standards scripts.

Bazel's build events, a log of the build, tell which files were compiled. A
database from an earlier run has no such log, so step 4 then only looks for
errors and for a database without any compiler. The limits of the check are in
the [README](../README.md), under "Extraction check".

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
        query["diagnostic query<br/>extracted compilations"]
        check["extraction check<br/>diagnostics and source paths"]
    end

    subgraph downloads["Pinned downloads (external repositories of the module's Bazel)"]
        codeql["CodeQL bundle<br/>CLI · tracer · C++ extractor"]
        packs["coding-standards release<br/>C++ packs · scripts"]
    end

    subgraph traced["Traced bazel build (inner, local, no caches)"]
        launcher["linux-sandbox / process-wrapper"]
        compiler["compiler"]
        events[/"build events<br/>compile actions"/]
        launcher --> compiler
    end

    subgraph outbase["Bazel output base (temporary)"]
        database[("CodeQL database<br/>or --database")]
    end

    subgraph outdir["Output directory (bazel info output_path or --output-dir)"]
        sarif[/"&lt;analysis-name&gt;.sarif"/]
        extraction_report[/"analysis_reports/&lt;analysis-name&gt;.extraction.json"/]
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
    cli -->|4 check extraction| check
    events -.-> check
    database -.-> query
    query -. extracted paths .-> check
    database -. diagnostics .-> check
    check --> extraction_report
    cli -->|5 analyze with packs| codeql
    packs -.-> codeql
    database --> codeql
    codeql --> sarif
    cli -->|6 recategorize, reports| packs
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
        extraction["extraction<br/>diagnostics and build events"]
        analysis["analysis<br/>query packs"]
        coding_standards["coding_standards<br/>recategorizations, reports"]
        sarif["sarif<br/>normalization"]
    end
    lua["bazel_launchers.lua<br/>tracer configuration"] --> database
    cli --> database --> db[(CodeQL database)]
    database -->|compile actions| extraction
    db --> extraction
    cli --> extraction
    extraction --> extraction_report[/"extraction report"/]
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
| `build_events` | Reads which C/C++ files the traced build compiled. |
| `extraction` | Checks that CodeQL reported no errors and that the files of Bazel's `CppCompile` steps are in the database. |
| `analysis` | Query packs and suites, `codeql database analyze`. |
| `coding_standards` | Guideline recategorizations and compliance reports. |
| `sarif` | Canonical order of rules, artifacts, results and paths. |
| `files` | Paths and YAML, shared by the modules. |

The package is a uv workspace member for the unit tests and type checks only;
it is not published as a wheel. Whether the analysis stays a nested
`bazel run` or becomes a launcher outside Bazel is open.
