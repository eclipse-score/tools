<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# CodeQL analysis

> [!IMPORTANT]
> **Limited and incomplete.** The analysis works, but it does not meet all of
> its [use cases and requirements](docs/requirements.md) yet, and several
> decisions are open in the [decision record](https://github.com/eclipse-score/tools/issues/88).
> The interface, defaults and outputs can still change incompatibly. Pin the
> version you depend on.

`codeql_analysis` defines a `bazel run` target that analyses C/C++ code with
CodeQL and the [CodeQL Coding Standards](https://github.com/github/codeql-coding-standards):
MISRA C++:2023 by default, and AUTOSAR C++, CERT C++, MISRA C or CERT C on
request ([Rule sets](#rule-sets)).

- **Traced build**: the database is created by tracing a real `bazel build` of
  the given targets. CodeQL sees every compile action (see
  [Compilers](#compilers)), so rules across translation units work, and the
  run fails if one is missing ([Extraction check](#extraction-check)). Caches
  are bypassed for this build, so every action runs.
- **Pinned and offline**: CodeQL bundle, coding-standards sources and the
  pre-compiled query packs of the coding-standards release are Bazel
  repositories pinned by sha256. The queries of the analysis and of the
  reports are pre-compiled.
- **Reproducibility**: the SARIF is written in a canonical order. Runs on the
  same code can still differ by a few results: CodeQL extracts each header
  once per database, in the context of the first compilation that includes
  it, and that compilation depends on the order of Bazel's parallel actions.
  Compare runs by their findings, not by exact counts.
- **Coding standards workflow**: deviations from every `coding-standards.yml`
  in the workspace are applied, guideline recategorizations of the configured
  file are applied to the SARIF, and the compliance reports of the coding
  standards (`analysis_report`) are written next to it, to
  `analysis_reports/<output-prefix>/`.

## Usage

```starlark
# MODULE.bazel
bazel_dep(name = "score_tools", version = "<release>")
```

```starlark
# BUILD
load("@score_tools//codeql:defs.bzl", "codeql_analysis")

codeql_analysis(
    name = "codeql",
    targets = ["//score/..."],
    # Bazel configs of the traced build, e.g. the toolchain that builds the
    # product (see "Compilers").
    build_configs = ["score-linux-x86_64"],
    coding_standards_config = "quality/coding-standards.yml",
)
```

```bash
bazel run //:codeql -- --output-dir=/tmp/codeql --output-prefix=codeql-linux
# Another platform, e.g. QNX
bazel run //:codeql -- --build-config=qnx --output-prefix=codeql-qnx
```

Arguments after `--` are appended to the ones of the macro: `--target`
(several patterns per flag allowed, exclusions as `--target=-//pkg/...`),
`--build-config`, `--bazel-arg` and `--suite` add to the configured lists
(`--suite` only with a pack that `suites` already names), `--output-dir`
(default: `bazel info output_path`), `--output-prefix`, `--sarif-category`
(Code Scanning category, default: `--output-prefix`), `--database` /
`--database-path` (keep the database there, outside `/tmp`, instead of in a
temporary directory in Bazel's output base),
`--include-testonly` (analyse test code, too),
`--phase=create-database|analyze-database` (only one half, on the kept
`--database`), `--query-spec` (analyse one query from the coding-standards
sources instead of the suites, e.g. to debug a rule) and `--bazel` (Bazel
executable of the traced build, e.g. a wrapper that adds startup options).

| Attribute | Meaning |
| --- | --- |
| `targets` | Bazel target patterns to build and analyse. |
| `build_configs` | `--config` values of the traced build. |
| `bazel_args` | Further flags of the traced build. |
| `include_testonly` | Build the targets as given, including `testonly` ones (tests, mocks, test helpers). By default, only C/C++ (`cc_*`) targets that are not `testonly` are built; mark mocks and test helpers `testonly`, otherwise they are analysed as production code. |
| `keep_going` | Analyse what was built even if some targets fail to build. |
| `suites` | Query suites as `<pack>:<suite>`, run together; default `["misra-cpp:misra-cpp-default"]`. See [Rule sets](#rule-sets). |
| `coding_standards_config` | Workspace-relative `coding-standards.yml` whose guideline recategorizations are applied to the SARIF. |
| `codescanning_config` | CodeQL code scanning config; its `query-filters` apply to the queries of all suites. |

## Rule sets

The rules come from the pre-compiled packs of the pinned
[CodeQL Coding Standards release](https://github.com/github/codeql-coding-standards/releases).
`suites` selects any suite of any of these packs; all suites run in one pass
over the database and end up in one SARIF.

| Pack | Standard | Suites (`codeql-suites/`) |
| --- | --- | --- |
| `misra-cpp` | MISRA C++:2023 | `misra-cpp-default`, `-mandatory`, `-required`, `-advisory`, `-single-translation-unit` |
| `autosar-cpp` | AUTOSAR C++ (R22-11) | `autosar-default`, `-required`, `-advisory`, `-audit`, `-single-translation-unit` |
| `cert-cpp` | SEI CERT C++ (2016) | `cert-cpp-default`, `-l1`, `-l2`, `-l3`, `-single-translation-unit` |
| `misra-c` | MISRA C | `misra-c-default`, `-mandatory`, `-required`, `-advisory`, `-audit`, `-strict` |
| `cert-c` | SEI CERT C | `cert-c-default`, `-l1`, `-l2`, `-l3`, `-recommendation` |

The table shows the main suites of release 2.63.0, `-l1` standing for
`cert-cpp-l1` and so on. A suite that a pack lacks fails the run with the
list of the suites it has. For example, MISRA C++ together
with the CERT C++ rules of level 1:

```starlark
codeql_analysis(
    name = "codeql",
    targets = ["//score/..."],
    suites = [
        "misra-cpp:misra-cpp-default",
        "cert-cpp:cert-cpp-l1",
    ],
)
```

To leave out single rules or tags, give a `codescanning_config` with
`query-filters`, e.g.:

```yaml
query-filters:
  - exclude:
      id: cpp/misra/goto-statement-should-not-be-used
```

Bazel downloads only the packs that `suites` names. Deviations and guideline
recategorizations of `coding-standards.yml` apply to every standard. The
compliance reports cover the C++ standards; findings of MISRA C and CERT C are
only in the SARIF.

## CI and GitHub Code Scanning

The SARIF can be uploaded to GitHub Code Scanning as it is. Code Scanning keeps
one set of alerts per category, and the category of the SARIF is the output
prefix, so analyses of several toolchains or platforms keep their own alerts.
Findings removed by deviation records are not in the SARIF.

```yaml
jobs:
  codeql:
    runs-on: ubuntu-24.04
    permissions:
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@v7
      - run: bazel run //:codeql -- --output-dir=codeql --output-prefix=codeql-linux
      - uses: github/codeql-action/upload-sarif@v4
        with:
          sarif_file: codeql/codeql-linux.sarif
```

## Compilers

Analyse with the compiler that builds the product, e.g. the S-CORE GCC for
Linux and `qcc` for QNX. CodeQL extracts the code the way the traced compiler
sees it: with its predefined macros, built-in headers and include paths.
Another compiler selects other `#if` branches and headers, so findings on a
substitute compiler do not carry over to the product.

CodeQL's tracer is an `LD_PRELOAD` library. On its own, it sees a compiler
invocation only from inside a dynamically linked process: the compiler itself
or a wrapper script that starts it. A statically linked compiler, such as the
S-CORE GCC, is invisible to it.

The analysis therefore adds a tracer configuration
([`bazel_launchers.lua`](bazel_launchers.lua)) that extracts each compilation
from the Bazel action launcher, `linux-sandbox` or `process-wrapper`. Both are
dynamically linked and get the action's command on their command line. The
toolchain needs no change and no wrapper. Remote execution is disabled for the
traced build in any case.

A dynamically linked compiler, also one behind a wrapper script, is still
extracted by CodeQL itself; the extraction from the launcher then finds the
compilation done and skips it. The launcher only adds what the tracer cannot
see. Its limits:

- Only a compiler that Bazel starts as the action's command is extracted from
  the launcher. A statically linked compiler that a script inside an action
  starts, e.g. in a `genrule` or a `rules_foreign_cc` build, stays invisible.
- The compiler's name has to match CodeQL's compiler patterns (`*cc*`,
  `*clang*`, `*++*`). Another statically linked compiler needs its pattern in
  `bazel_launchers.lua`.

| Toolchain | Status |
| --- | --- |
| S-CORE GCC 12 and 15 (Linux x86_64, aarch64) | ✅ Statically linked, extracted through the Bazel action launcher. |
| LLVM (Linux) | ✅ Traced by CodeQL itself. |
| QNX `qcc`/`q++` (SDP 8.0.4, 8.0.5) | ✅ Traced by CodeQL itself, with two corrections of compilations in `bazel_launchers.lua` for CodeQL bugs: `-nopipe`, which CodeQL's own configuration fails to add for `q++` ([github/codeql#23440](https://github.com/github/codeql/issues/23440)), and a libc++ macro that CodeQL's C++ front end needs ([github/codeql#23094](https://github.com/github/codeql/issues/23094)). Links run unchanged: in the SDP from qnx.com, `q++` is a symbolic link to `qcc`, and the tracer sees it as `qcc`, which links without the C++ standard library. Not in the end-to-end test, because the SDP needs credentials, but in the [downstream test](tests/README.md#downstream-regression-test). |

### Extraction check

A compiler that the tracer does not see, or whose code the extractor cannot
follow, does not fail the build: its code is just missing from the database,
and the analysis reports fewer findings. With QNX before the `q++`
correction, for example, every compilation was in the database, but most were
aborted at a header that the extractor could not find.

After the traced build, the run therefore compares the database with the C/C++
compile actions (`CppCompile`) that the build executed, from its build events
(`--build_event_json_file`, `--build_event_publish_all_actions`). It fails
before the analysis if, for a compile action that succeeded, the database
holds no compilation of its source file (_not extracted_) or the extraction
of that compilation was aborted (_extraction aborted_), e.g. on an `#include`
that the extractor could not open, or because the extractor crashed. The
message names the target, the source file and the cause. It also fails if
the database holds no compilation, or if no compile action names its source
file with `-c`, e.g. because the toolchain passes the arguments in a
parameter file. Not checked are failed actions (`keep_going`) and compile
actions without a C/C++ source file, such as header parsing or assembler.

A passing check writes one line to the log. Its report,
`analysis_reports/<output-prefix>.extraction.json`, next to the compliance
reports, lists all missing compilations and every compiler whose
compilations the database holds, with their number. A substitute compiler,
such as the host compiler instead of the production one, shows up there.

The paths are the ones the extractor mimicked, as the action names them: the
S-CORE GCC as its driver, e.g.
`external/<repository>_pkg/bin/x86_64-unknown-linux-gnu-g++`; LLVM as the
wrapper script that its actions start, `external/<repository>/bin/cc_wrapper.sh`,
or as the `clang-<version>` it starts, whichever is extracted first; and a
dynamically linked GCC driver, such as QNX `q++`, as the compiler proper it
starts (`cc1`, `cc1plus`). Compilers of exec tools built from source, e.g.
code generators, appear, too.

## Architecture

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
        extraction["extraction<br/>extraction check"]
        build_events["build_events<br/>compile actions"]
    end
    lua["bazel_launchers.lua<br/>tracer configuration"] --> database
    cli --> database --> db[(CodeQL database)]
    database --> build_events --> extraction
    cli --> analysis --> out[/"SARIF"/]
    db --> extraction & analysis
    cli --> extraction --> reports[/"analysis_reports/"/]
    cli --> coding_standards --> reports
    cli --> sarif
```

| Module | Responsibility |
| --- | --- |
| `cli` | Parses the arguments, resolves them into `options`, runs the phases. |
| `options` | Resolved options of a run: tools, traced build, analysis. |
| `database` | `codeql database init` with the tracer configuration, deviations, traced `bazel build`, `finalize`. |
| `analysis` | Query pack and suite, `codeql database analyze`. |
| `coding_standards` | Guideline recategorizations and compliance reports. |
| `sarif` | Canonical order of rules, artifacts, results and merged messages. |
| `build_events` | Compile actions of the traced build, from its build events. |
| `extraction` | Compares the new database with the compile actions; lists its compilers. |
| `files` | Paths, YAML and the isolated environment of CodeQL commands. |
| `../queries/` | Diagnostic queries, e.g. the compilations of the database. |

The package is a uv workspace member for the unit tests and type checks only;
it is not published as a wheel. Whether the analysis stays a nested
`bazel run` or becomes a launcher outside Bazel is open, see the
[next steps](https://github.com/eclipse-score/tools/issues/88#issuecomment-7395490779)
of the decision record.

## Updating the pins

The CodeQL bundle, `CODEQL_CODING_STANDARDS_VERSION` and the pack sha256 in
`MODULE.bazel` must be updated together: each coding-standards release names
the CodeQL CLI version it supports. The Python dependencies of the coding
standards scripts are locked in `third_party/requirements_lock.txt`
(`bazel run //codeql/third_party:pip_requirements.update`).

`bazel_launchers.lua` uses CodeQL's tracer API, described in
`tools/tracer/base.lua` of the bundle, and needs CodeQL 2.16.0 or newer. It
also relies on how Bazel passes the action's command to its launchers. The
end-to-end test checks both with the S-CORE GCC 12 and 15 and with LLVM, under
`linux-sandbox`; run it after updating the bundle or Bazel. The
[downstream test](tests/README.md#downstream-regression-test) shows how an
update changes the findings on real S-CORE modules.
