<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# CodeQL analysis: use cases and requirements

> [!NOTE]
> **Draft.** Derived from the [decision record](https://github.com/eclipse-score/tools/issues/88)
> and its [next steps](https://github.com/eclipse-score/tools/issues/88#issuecomment-7395490779).
> The use cases are written like those of the
> [tool verification report draft](https://github.com/eclipse-score/coverage_tool/blob/main/docs/verification/tool_verification_report_draft.rst)
> of `coverage_tool`.

S-CORE modules use the CodeQL analysis to check their C/C++ code against the
coding guidelines of the
[CodeQL Coding Standards](https://github.com/github/codeql-coding-standards),
MISRA C++:2023 by default.

The tool consumes the Bazel targets and configs of one platform, the
`coding-standards.yml` files of the module with their deviation records and
guideline recategorizations, and a code scanning config. It traces a build of the
targets, analyses the resulting CodeQL database and produces a SARIF file and
the compliance reports of the CodeQL Coding Standards.

## UC-1: Find coding-guideline violations during development

Contributors see the findings of their pull request in GitHub Code Scanning
and fix them or record a deviation. Committers use them when reviewing
changes. Contributors reproduce a finding by running the analysis on their
checkout, or a single rule on a kept database.

## UC-2: Provide coding-guideline compliance evidence for safety-related use

Module verification shows that the code for safety-related use complies with
the coding guidelines, or that each remaining violation has a justified
deviation.

The analysis supplies, for each platform of the module, the SARIF file and the
compliance reports of the CodeQL Coding Standards: the guideline compliance,
deviations and recategorizations reports. The module archives them for the
revision under verification. The inspection reviews the remaining findings
and the deviation records. Only runs that complete provide evidence.

## Tool requirements

Each requirement states what a use case relies on.

| ID | Requirement | Use cases |
| --- | --- | --- |
| `scope` | **Analysis scope:** The tool shall report findings only for files of the workspace that the build of the declared targets compiles for the platform of the run, and not for targets marked `testonly`. | UC-1, UC-2 |
| `completeness` | **Complete analysis:** The tool shall analyse every compilation of a file in scope, with the compiler and the options of the build. | UC-1, UC-2 |
| `rule_set` | **Rule set:** The tool shall run exactly the rules of the rule set that the module selects from the pinned CodeQL Coding Standards and from CodeQL's own C/C++ queries. The default is MISRA C++:2023. | UC-1, UC-2 |
| `deviations` | **Deviations:** A finding shall be suppressed or recategorized if and only if a deviation record or a guideline recategorization with a justification applies to it. A suppressed finding shall stay traceable: the SARIF for Code Scanning omits it, and a second SARIF keeps it, marked as suppressed, for any further use. | UC-1, UC-2 |
| `valid_run` | **No results without a valid run:** The tool shall provide results only when every step of the run succeeded. It shall fail when compilations of the expected compiler were not analysed, a file could not be extracted, or a query or a report failed. | UC-2 |
| `code_scanning` | **Code Scanning results:** The tool shall provide the findings as SARIF with one category per platform, so that the results of one platform do not replace those of another in GitHub Code Scanning. | UC-1 |
| `reports` | **Compliance reports:** The tool shall provide the compliance reports of the CodeQL Coding Standards and a summary of the run that names the compilers, the tool versions and the number of findings. | UC-2 |
