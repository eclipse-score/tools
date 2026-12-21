<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# CodeQL analysis for C/C++

Checks C/C++ code that you build with Bazel against coding standards such as
MISRA C++. Other languages do not need this tool: GitHub can check them directly,
see [How to check your code with CodeQL on GitHub](docs/workflows.md).

> [!IMPORTANT]
> **Limited and incomplete.** The analysis works, but it does not meet all of
> its [use cases and requirements](docs/requirements.md) yet, and several
> decisions are open in the [decision record](https://github.com/eclipse-score/tools/issues/88).
> The interface, defaults and outputs can still change incompatibly. Pin the
> version you depend on.

`codeql_analysis` defines a `bazel run` target that analyses C/C++ code with
CodeQL and the [CodeQL Coding Standards](https://github.com/github/codeql-coding-standards):
MISRA C++:2023 by default, and AUTOSAR C++, CERT C++ or CodeQL's own security
and quality checks on request ([Rule sets](#rule-sets)).

- **Traced build**: the database is created by tracing a real `bazel build` of
  the given targets. CodeQL sees every compile action (see
  [Compilers](#compilers)), so rules across translation units work. Caches
  are bypassed for this build, so every action runs.
- **Extraction check**: before the analysis, the database is checked for
  completeness. The run fails if
  - CodeQL saw no compiler at all,
  - CodeQL reported an error for a file, or
  - Bazel compiled a C/C++ file that is not in the database.

  If a file is compiled more than once, it only has to be in the database once.
  Build tools, e.g. code generators, are neither analysed nor checked. The
  compilers that CodeQL saw and all failed or missing files are listed in
  `analysis_reports/<analysis-name>.extraction.json`. With
  `--phase=analyze-database` there is no build, so the last check is skipped.
  The check uses a small CodeQL query, which Bazel compiles once and caches.
- **Pinned and offline**: CodeQL bundle, coding-standards sources and the
  pre-compiled query packs of the coding-standards release are Bazel
  repositories pinned by sha256. The queries of the analysis and of the
  reports are pre-compiled.
- **Reproducibility**: SARIF rules, artifacts, results and paths are sorted.
  Merged messages keep CodeQL's order. Runs on the same code can still differ
  by a few results: CodeQL extracts each header
  once per database, in the context of the first compilation that includes
  it, and that compilation depends on the order of Bazel's parallel actions.
  Compare runs by their findings, not by exact counts.
- **Coding standards workflow**: deviations from every `coding-standards.yml`
  in the workspace are applied, guideline recategorizations of the configured
  file are applied to the SARIF, and the compliance reports of the coding
  standards (`analysis_report`) are written next to it, to
  `analysis_reports/<analysis-name>/`.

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
bazel run //:codeql -- --output-dir=/tmp/codeql --analysis-name=codeql-linux
# Another platform, e.g. QNX
bazel run //:codeql -- --build-config=qnx --analysis-name=codeql-qnx
```

Arguments after `--` are appended to the ones of the macro: `--target`
(several patterns per flag allowed, exclusions as `--target=-//pkg/...`),
`--build-config`, `--bazel-arg` and `--suite` add to the configured lists
(`--suite` only with a pack that `suites` already names), `--output-dir`
(default: `bazel info output_path`), `--analysis-name` (names the SARIF file,
report directory and Code Scanning category; use one per distinct analysis),
`--database` (keep the database there, outside `/tmp`, instead of in a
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

CodeQL checks code with *queries*: each looks for one kind of problem. A *pack*
is a collection of queries, and a *suite* is a named selection from a pack.
There are two sources of packs:

- the pinned [CodeQL Coding Standards release](https://github.com/github/codeql-coding-standards/releases),
  with one pack per coding standard, and
- the pinned CodeQL bundle, with CodeQL's own C/C++ queries in the pack
  `cpp-queries`. They do not belong to a coding standard.

`suites` can name any suites of the packs in this table. All of them run
together on one database, and their findings are in one SARIF file.

| Pack | Standard | Suites (`codeql-suites/`) |
| --- | --- | --- |
| `misra-cpp` | MISRA C++:2023 | `misra-cpp-default`, `-mandatory`, `-required`, `-advisory`, `-single-translation-unit` |
| `autosar-cpp` | AUTOSAR C++ (R22-11) | `autosar-default`, `-required`, `-advisory`, `-audit`, `-single-translation-unit` |
| `cert-cpp` | SEI CERT C++ (2016) | `cert-cpp-default`, `-l1`, `-l2`, `-l3`, `-single-translation-unit` |
| `cpp-queries` | None: CodeQL's own security and quality queries | `cpp-code-scanning` (what GitHub Code Scanning runs by default), `cpp-security-extended`, `cpp-security-and-quality` |

The table shows the main suites of release 2.63.0, `-l1` standing for
`cert-cpp-l1` and so on. A suite that a pack lacks fails the run before the
build, with the list of the suites it has. For example, MISRA C++ together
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

Bazel downloads only the packs that `suites` names. `cpp-queries` is part of
the CodeQL bundle, so it needs no extra download.

The old suites `cpp-lgtm` and `cpp-lgtm-full` of `cpp-queries` are rejected.
With them, comments such as `// lgtm[...]` or `// codeql[...]` in the source
would suppress findings of all suites, without a deviation record. Their checks
are also in `cpp-security-and-quality`.

Deviations and guideline recategorizations of `coding-standards.yml` apply to
every standard. The compliance reports cover only the coding standards. Findings
of `cpp-queries` are in the SARIF file, but not in these reports. If `suites`
names no coding standard, there is no `guideline_compliance_summary.md`.
MISRA C and CERT C are [not supported yet](https://github.com/eclipse-score/tools/issues/118).

## CI and GitHub Code Scanning

The SARIF can be uploaded to GitHub Code Scanning as it is. Code Scanning keeps
one set of alerts per category, and the category of the SARIF is the analysis
name, so analyses of several toolchains or platforms keep their own alerts.
Findings removed by deviation records are not in the SARIF.

To set this up in your repository, follow
[How to check your code with CodeQL on GitHub](docs/workflows.md). It also shows
how to check other languages, such as Python or Rust.

> [!IMPORTANT]
> GitHub rejects your results while CodeQL's *default setup* is on in your
> repository. Before you turn it off, add the other languages that it checks to
> your workflow. Otherwise GitHub no longer checks them.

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
| LLVM (Linux) | ✅ Traced by CodeQL itself. The CodeQL 2.23.9 frontend receives a declaration for Clang 22's `__builtin_elementwise_sqrt` through `src/clang_builtins.h`, which fixes extraction of the SSE headers on x86. Some newer AVX intrinsics still cause extraction errors. |
| QNX `qcc`/`q++` (SDP 8.0.4, 8.0.5) | ✅ Traced by CodeQL itself, with two corrections of compilations in `bazel_launchers.lua` for CodeQL bugs: `-nopipe`, which CodeQL's own configuration fails to add for `q++` ([github/codeql#23440](https://github.com/github/codeql/issues/23440)), and a libc++ macro that CodeQL's C++ front end needs ([github/codeql#23094](https://github.com/github/codeql/issues/23094)). Links run unchanged: in the SDP from qnx.com, `q++` is a symbolic link to `qcc`, and the tracer sees it as `qcc`, which links without the C++ standard library. Not in the end-to-end test, because the SDP needs credentials, but in the [downstream test](tests/README.md#downstream-regression-test). |

## Architecture

The [architecture overview](docs/architecture.md) describes the traced build,
analysis and outputs.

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
