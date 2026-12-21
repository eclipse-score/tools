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

- `unit/`: unit tests of the modules in `src/` (`test_<module>.py`) for what
  the e2e test cannot provoke, part of the default `uv run pytest`.
- `e2e/`: end-to-end test, a real traced Bazel build and CodeQL analysis of a
  small sample project with known violations, a `testonly` helper and a
  deviation record. Each C++ target is analysed on its own and both together,
  and the production target with the MISRA C++ and CERT C++ suites at once,
  with every toolchain in `TOOLCHAINS`: the S-CORE GCC 12 and 15 for x86_64
  and aarch64, and LLVM. One more analysis runs CodeQL's own queries together
  with MISRA C++, only with the S-CORE GCC 12 for x86_64. Its database is then
  analysed again with CodeQL's own queries alone, without a second build.
  Each toolchain is a config in `e2e/.bazelrc`.
  It needs Linux and Bazel and takes minutes per toolchain. CI runs one job per
  toolchain; run one locally with
  `uv run pytest codeql/tests/e2e/test_e2e.py -k score-gcc-12-x86_64`.
  To add a toolchain, add its config, its `TOOLCHAINS` entry and its entry in
  the CI matrix (`.github/workflows/tests.yml`).
- `downstream/`: downstream regression test, see below.

## Downstream regression test

`downstream/test_downstream.py` analyses real S-CORE modules with the CodeQL
analysis of this checkout and compares the findings with a checked-in
baseline per module and toolchain. A change of the tool that changes findings
shows up as a diff of the baselines.

- **Modules**: `downstream/pins.json` pins each module to a commit, and
  `MODULES` names a production subset of its targets that builds in a few
  minutes. The test checks the commit out into `downstream/modules/<module>` (ignored by Git and Bazel),
  points the module's `score_tools` dependency at this checkout and adds a
  `codeql_analysis` target. The checkout stays between runs, so that Bazel
  reuses its output base.
- **Toolchains**: the S-CORE GCC 12 (`score-gcc-12-x86_64`), QNX `qcc`/`q++`
  for x86_64 (`qnx-x86_64`) and LLVM (`llvm`), each with the module's own
  Bazel config where it has one; see the table.
- **Baselines**: `downstream/baselines/<module>-<toolchain>.txt`, one SARIF
  result per line, sorted: `<rule id>  <path>:<line>:<column>`, with
  `  (<n> alerts)` when CodeQL merged several alerts into one result. The
  messages are left out: those of merged results link to headers, and which
  alerts a header contributes varies between runs (see Tolerance).
- **Tolerance**: some findings flip between identical runs. The extractor
  writes each header and template instantiation once per database, for the
  first compilation that reaches it, and Bazel's order varies. Each build
  therefore has a `tolerance`: the number of baseline lines, added plus
  removed, by which a run may differ without failing. It is 1.5 times the
  largest difference from the baseline in repeated local and CI runs, rounded
  up, and at least 2. Any difference is printed as a pytest warning;
  a failure prints it in the assertion message. A run must also report no
  extraction error; only such a run rewrites a baseline.

| Module | Toolchain | Bazel config | Observed baseline differences | Tolerance |
| --- | --- | --- | --- | --- |
| baselibs | `score-gcc-12-x86_64` | `score-linux-x86_64` | 0–3 | 5 |
| baselibs | `qnx-x86_64` | `score-qnx-x86_64-sdp_8.0.5` | 4–6 | 9 |
| baselibs | `llvm` | none for builds; the flags of `coverage:llvm_cov` | 0–6 | 9 |
| communication | `score-gcc-12-x86_64` | `linux_x64_gcc_12` | 0–41 | 62 |
| communication | `qnx-x86_64` (SDP 8.0.4) | `qnx_x86_64` | 0–26 | 39 |
| communication | `llvm` | none; the toolchain flag of its sanitizer configs | 75–94 | 141 |
| persistency | `score-gcc-12-x86_64` | `score-linux-x86_64` | 0 | 2 |
| persistency | `qnx-x86_64` (SDP 8.0.5) | `score-qnx-x86_64` | 0 | 2 |
| persistency | `llvm` | `codeql` | 0–16 | 24 |

Nearly all of the variance in communication and in baselibs with LLVM
comes from one rule, `cpp/misra/type-aliases-declaration`, in persistency
from `cpp/misra/object-used-while-in-potentially-moved-from-state`.
The Baselibs QNX and communication LLVM ranges include differences observed
after the CodeQL 2.25.6 upgrade against baselines made with an older version.
The Baselibs GCC 12 baseline uses CodeQL 2.23.9.

Run the QNX regression test for baselibs (takes a few minutes):

```bash
uv run --locked pytest "codeql/tests/downstream/test_downstream.py::test_findings_match_the_baseline[baselibs-qnx-x86_64]"
```

After changing a module pin or intentionally changing the findings, regenerate
the baselines and review the diff:

```bash
CODEQL_UPDATE_BASELINE=1 uv run --locked pytest codeql/tests/downstream/test_downstream.py
```

A weekly workflow (`.github/workflows/codeql-downstream-update.yml`, also
started by hand) moves every module to the current commit of its main branch
and rewrites all baselines from runs with it. If every run passes, it pushes
the pins and baselines to main as `eclipse-score-bot`; if a run fails or main
rejects the push, it opens or updates a pull request from
`bot/codeql-downstream-update` instead, whose checks show what broke. It keeps
the tolerances; measure the variance again when a module's findings change
much.

Prerequisites, without which the test skips a build locally and fails on CI:

- QNX: the license at `/opt/score_qnx/license/licenses`, and for the download
  of the SDP either a GitHub token with read access to
  `eclipse-score/qnx_sdp_pkg` (SDP 8.0.5, `GH_TOKEN` or `~/.netrc`) or
  qnx.com credentials (SDP 8.0.4, `~/.netrc`).
- LLVM in baselibs and persistency: their LLVM toolchains use the C++
  standard library of the host's newest GCC, and the findings depend on its
  headers. The build pins those of GCC 13, the default of Ubuntu 24.04
  (GitHub's runner image also has newer ones), so it needs
  `/usr/lib/gcc/x86_64-linux-gnu/13` and `/usr/include/c++/13`.

CI runs one job per module and toolchain, `codeql_downstream`: GCC 12 and
LLVM in `.github/workflows/tests.yml`, QNX in
`.github/workflows/codeql-downstream-qnx.yml`. The QNX jobs need the
organization secrets `SCORE_QNX_LICENSE`, `SCORE_QNX_USER`, `SCORE_QNX_PASSWORD`
and `SCORE_BOT_QNX_PKG_PAT`, and follow the
[QNX pattern](https://github.com/eclipse-score/cicd-workflows/blob/main/.github/workflows/bazel-qnx.md)
of cicd-workflows: internal pull requests run on `pull_request`, pull requests
from forks and Dependabot on `pull_request_target`, forks only after a
committer approved the run in the `workflow-approval` environment. All jobs
use the local action `.github/actions/codeql-downstream`. To add a module,
add it to `pins.json`, `MODULES` and the matrices of `tests.yml`,
`codeql-downstream-qnx.yml` and `codeql-downstream-update.yml`. To add a
toolchain, add it to `Toolchain`, configure its builds in `MODULES` and
add it to the relevant workflow. Generate a baseline for each new build.
