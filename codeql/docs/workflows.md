<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# How to check your code with CodeQL on GitHub

CodeQL looks for mistakes in your code, e.g. bugs, security problems or broken
MISRA rules. GitHub shows what it finds in your pull requests and in the
*Security and quality* tab of your repository.

## You build C/C++ code with Bazel

Use our tool [`codeql_analysis`](../README.md) in your own workflow. Follow the
[four steps](#step-1-look-up-what-is-checked-today). They also cover the other
languages in your repository.

Why: CodeQL can only understand a C/C++ file if it knows how the file is
compiled, e.g. with which compiler, include paths and macros. With Bazel, only
the build itself knows this. Our tool runs your real Bazel build and watches
every compiler call. So CodeQL sees your code exactly as your compiler does. It
checks MISRA C++ and other coding standards, and it looks for security problems.

GitHub's *default setup* is not enough for this code. It does not build your
code, so it has to guess how it is compiled, and it does not know MISRA C++.

> [!IMPORTANT]
> A repository can use default setup or its own workflow, but not both: GitHub
> does not accept results from a workflow while default setup is on. So your
> workflow must check all your languages, not only C/C++. Otherwise GitHub no
> longer checks e.g. Python or your workflow files after the switch, and nobody
> gets a warning. The steps make sure that your workflow takes over.

## You have no C/C++ code with Bazel

GitHub's *default setup* is enough, e.g. for Python, JavaScript, GitHub Actions
and Rust with a `Cargo.toml`. You need no workflow:

1. [Turn default setup on](#turn-default-setup-on-or-off).
2. Wait for the first run. Then open *Security and quality* → *Code scanning* →
   *Tool status* and check that your languages are there.

That is all. There are only two reasons to use your own workflow instead and to
follow the four steps:

- You build Rust code only with Bazel. Default setup cannot check it.
- You want to see findings in pull requests from forks before they are merged.
  Default setup checks these pull requests only after the merge.

## Step 1: Look up what is checked today

Your workflow must check everything that is checked today. So first find out
what that is.

1. Is default setup on? To find out, see
   [Turn default setup on or off](#turn-default-setup-on-or-off). If it is on,
   open *Security and quality* → *Code scanning* → *Tool status* and note the
   languages. You need this list in step 3. Do not turn default setup off yet.
   You do that in step 4.
2. Does your repository already have a workflow that sends CodeQL results to
   GitHub? Then keep this file and skip step 2. In step 3, add the jobs that
   are missing and keep the jobs that you still need.

If both answers are no, nothing is checked today. Go on with step 2.

## Step 2: Create the workflow file

Create `.github/workflows/codeql.yml` with this content. It only works after you
have added at least one job in the next step.

```yaml
name: CodeQL

on:
  pull_request:

  # Only needed if your repository uses a merge queue.
  merge_group:

  push:
    branches: [main] # your default branch

  # Once a week, because new CodeQL versions can find more problems.
  schedule:
    - cron: "0 3 * * 1"

permissions:
  contents: read

jobs:
```

## Step 3: Add your languages

Copy the jobs that you need to the end of the file. Keep the spaces at the start
of the lines. At the end of this step there is a
[complete example](#complete-example) to compare with.

### C/C++ with Bazel

Add `score_tools` to your `MODULE.bazel`. Use the latest
[release](https://github.com/eclipse-score/tools/releases).

```starlark
bazel_dep(name = "score_tools", version = "<version>")
```

`score_tools` is in the Bazel registry of S-CORE. Your `.bazelrc` needs these
lines, most S-CORE repositories already have them:

```text
common --registry=https://raw.githubusercontent.com/eclipse-score/bazel_registry/main/
common --registry=https://bcr.bazel.build
```

Add this to the `BUILD` file in the main directory of your repository. List the
C/C++ targets that you want to check, and use the same `--config` as in your
normal build. This example is for `bazel build --config=linux //src/...`:

```starlark
load("@score_tools//codeql:defs.bzl", "codeql_analysis")

codeql_analysis(
    name = "codeql",
    targets = ["//src/..."],
    build_configs = ["linux"],  # remove this line if you use no --config
    suites = [
        "misra-cpp:misra-cpp-default",  # MISRA C++:2023
        "cpp-queries:cpp-code-scanning",  # security problems, as in default setup
    ],
)
```

Try it on a Linux machine:

```bash
bazel run //:codeql -- --analysis-name=codeql-linux
```

If it works, the last line starts with `SARIF written to`. This is the file with
the findings. Now add the job:

```yaml
  cpp:
    name: CodeQL (C/C++)
    runs-on: ubuntu-24.04
    permissions:
      contents: read
      security-events: write # to show the findings on GitHub

    steps:
      - uses: actions/checkout@v7

      - run: bazel run //:codeql -- --output-dir=codeql --analysis-name=codeql-linux

      - uses: github/codeql-action/upload-sarif@v4
        with:
          sarif_file: codeql/codeql-linux.sarif
```

What this job does:

- It checks the MISRA C++:2023 rules and looks for security problems, but not in
  code that is marked `testonly`. To change this, see
  [Rule sets](../README.md#rule-sets) and [Usage](../README.md#usage).
- It takes at least as long as a full build without a cache. CodeQL has to watch
  every compiler call, so Bazel cannot reuse results of earlier builds.

### Python, JavaScript and GitHub Actions

This job checks one language per entry in `language`. The example checks Python
and your workflow files. Replace the list with your languages, separated by
commas. It must contain every language from your list from step 1, with two
exceptions: `c-cpp`, if the job above checks your C/C++ code, and Rust that you
build only with Bazel, because it gets its own job, see [Rust](#rust).

| Value | What is checked |
| --- | --- |
| `python` | Python |
| `javascript-typescript` | JavaScript and TypeScript |
| `actions` | GitHub Actions workflow files |
| `rust` | Rust with a `Cargo.toml`, see [Rust](#rust) |

For other languages, see
[GitHub's list](https://docs.github.com/en/code-security/reference/code-scanning/workflow-configuration-options).
Some of them need another `build-mode`.

```yaml
  other-languages:
    name: CodeQL (${{ matrix.language }})
    runs-on: ubuntu-24.04
    permissions:
      contents: read
      security-events: write # to show the findings on GitHub

    strategy:
      fail-fast: false
      matrix:
        language: [python, actions]

    steps:
      - uses: actions/checkout@v7

      - uses: github/codeql-action/init@v4
        with:
          languages: ${{ matrix.language }}
          build-mode: none

      - uses: github/codeql-action/analyze@v4
        with:
          category: /language:${{ matrix.language }}
```

### Rust

**You have a `Cargo.toml` for all your Rust code:** add `rust` to the languages
in the job above.

**You build your Rust code only with Bazel:** CodeQL first needs a list of your
Rust code. This command creates it. Replace the targets with yours:

```bash
bazel run @rules_rust//tools/rust_analyzer:gen_rust_project -- //src/... //tests/...
```

If your build needs a `--config=...`, add it after the `--`, before the targets.
Check that there is now a file `rust-project.json` in the main directory of your
repository and that it lists all your crates. Do not commit it.

Then add the job. Replace the command in it with the one that worked for you:

```yaml
  rust:
    name: CodeQL (Rust)
    runs-on: ubuntu-24.04
    permissions:
      contents: read
      security-events: write # to show the findings on GitHub

    steps:
      - uses: actions/checkout@v7

      - run: bazel run @rules_rust//tools/rust_analyzer:gen_rust_project -- //src/... //tests/...

      - uses: github/codeql-action/init@v4
        with:
          languages: rust
          build-mode: none

      - uses: github/codeql-action/analyze@v4
        with:
          category: /language:rust
```

CodeQL also needs `rustup` and `cargo`. The runner `ubuntu-24.04` has both.

We have tried this only on a developer machine and with one repository so far.
Please tell us if it does not work for you.

Keep using Clippy. CodeQL adds some security checks for Rust, but it does not
replace Clippy.

### Complete example

This is the whole file for a repository with C/C++, Python and workflow files:

```yaml
name: CodeQL

on:
  pull_request:

  # Only needed if your repository uses a merge queue.
  merge_group:

  push:
    branches: [main] # your default branch

  # Once a week, because new CodeQL versions can find more problems.
  schedule:
    - cron: "0 3 * * 1"

permissions:
  contents: read

jobs:
  cpp:
    name: CodeQL (C/C++)
    runs-on: ubuntu-24.04
    permissions:
      contents: read
      security-events: write # to show the findings on GitHub

    steps:
      - uses: actions/checkout@v7

      - run: bazel run //:codeql -- --output-dir=codeql --analysis-name=codeql-linux

      - uses: github/codeql-action/upload-sarif@v4
        with:
          sarif_file: codeql/codeql-linux.sarif

  other-languages:
    name: CodeQL (${{ matrix.language }})
    runs-on: ubuntu-24.04
    permissions:
      contents: read
      security-events: write # to show the findings on GitHub

    strategy:
      fail-fast: false
      matrix:
        language: [python, actions]

    steps:
      - uses: actions/checkout@v7

      - uses: github/codeql-action/init@v4
        with:
          languages: ${{ matrix.language }}
          build-mode: none

      - uses: github/codeql-action/analyze@v4
        with:
          category: /language:${{ matrix.language }}
```

## Step 4: Turn it on

1. Open a pull request with your changes. The CodeQL jobs start.
2. If default setup is on, the jobs fail in their last step with the message
   `CodeQL analyses from advanced configurations cannot be processed when the
   default setup is enabled`. This is expected. All steps before it must pass.
3. [Turn default setup off](#turn-default-setup-on-or-off). In `eclipse-score`
   this needs its own pull request in `.eclipsefdn`, which is usually merged
   within a few hours. Until your workflow is merged, too, nothing is checked.
   So do not wait long with the next steps.
4. Run the failed jobs again. All CodeQL jobs must be green. If the check
   *Code scanning results* is red, it has found something, see
   [What happens with the findings?](#what-happens-with-the-findings).
5. Merge the pull request and wait until the jobs have run again.
6. Open *Security and quality* → *Code scanning*. Here you see all findings. Click
   *Tool status* and check that there is a scan from today for each of your jobs.
   If *Tool status* still lists a configuration of default setup, delete it
   there. Otherwise its old findings stay open, even after you have fixed them.

## What happens with the findings?

- **All findings** are in *Security and quality* → *Code scanning*.
- **In a pull request**, GitHub shows the new findings in the lines that you
  changed.
- **The CodeQL jobs stay green** when there are findings. They only fail if the
  analysis itself does not work.
- **The check *Code scanning results* fails** if a pull request adds a finding
  with the severity `error`, `high` or `critical`. This stops the merge only if
  the rules of your repository require this check.

## Turn default setup on or off

### Repositories of `eclipse-score`

You cannot change this in the repository settings. All settings are in the file
[`otterdog/eclipse-score.jsonnet`](https://github.com/eclipse-score/.eclipsefdn/blob/main/otterdog/eclipse-score.jsonnet)
of the repository `.eclipsefdn`.

1. Find the entry of your repository. Search for its name in single quotes, e.g.
   `'baselibs'`. The entry starts with a line like
   `newDependableElementRepo('baselibs') {`.
2. Look for this line in the entry:

   ```jsonnet
   code_scanning_default_setup_enabled: true,
   ```

   `true` means on. `false` means off, and so does a missing line.
3. To change it, open a pull request in `.eclipsefdn`. The change is active once
   that pull request is merged and applied.

GitHub usually finds your languages by itself. If one is missing under *Tool
status*, add it to the entry of your repository like this. If the entry already
has such a line, add the language to it:

```jsonnet
code_scanning_default_languages+: ["python"],
```

If Rust is missing, use a workflow instead.

### Your own repository or a fork

Open *Settings* → *Advanced Security* and look at *CodeQL analysis*.

- To turn default setup on, select *Set up* → *Default* and click *Enable
  CodeQL*.
- To turn it off, open the menu next to *CodeQL analysis* and select *Disable
  CodeQL*.

## Something does not work?

**A job fails with `CodeQL analyses from advanced configurations cannot be
processed when the default setup is enabled`.** Default setup is still on. Turn
it off as described in step 4 and run the job again.

**GitHub says that the workflow file is invalid.** Most often the spaces at the
start of a line are wrong. Compare your file with the
[complete example](#complete-example).

**Bazel does not know `suites`, or `--analysis-name` is not a known argument.**
Your `score_tools` version is too old, see
[C/C++ with Bazel](#cc-with-bazel).

**A language has no new result.** Check that your workflow has a job for it. If it
has one, look for an error in the log of that job.

**CodeQL does not check all your Rust code.** Open `rust-project.json` and look
for the missing crate. Add its target to the command in the `rust` job.
