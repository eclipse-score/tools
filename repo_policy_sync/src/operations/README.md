<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# Built-in policy operations

Policy `ensure` entries use the operation types registered in
[`__init__.py`](__init__.py). This directory contains every operation
available to a policy; operation IDs are part of the policy file format and
must be registered before they can be used.

Use the catalogue below to choose an operation. The
[policy format reference](../../docs/reference/policy-format.md) is the
authoritative source for the complete schema, validation rules, and examples.

## Operations

| Operation | Use it for | Main behavior | Tests |
| --- | --- | --- | --- |
| `ensure_bazel_dependency` | Declaring a direct bzlmod dependency | Adds a `bazel_dep` with the configured module name and version when it is missing. | [`test_ensure_bazel_dependency.py`](../../tests/operations/test_ensure_bazel_dependency.py) |
| `ensure_bazel_dependency_dev_dependency` | Controlling whether a direct bzlmod dependency is development-only | Adds or changes `dev_dependency = True`, or removes the attribute when configured as false, in the repository-root `MODULE.bazel`. | [`test_ensure_bazel_dependency_dev_dependency.py`](../../tests/operations/test_ensure_bazel_dependency_dev_dependency.py) |
| `ensure_line` | Keeping one exact line in a text file | Inserts the desired line, removes configured replacements and duplicates, and creates a missing file. | [`test_ensure_line.py`](../../tests/operations/test_ensure_line.py) |
| `append_to_line` | Adding one word to the end of existing lines without removing anything | Appends the token to every line that matches a glob and does not contain it yet. Appends a fallback line when no line matches, creates a missing file, and rejects lines where the token would go into an inline comment. | [`test_append_to_line.py`](../../tests/operations/test_append_to_line.py) |
| `sync_managed_block` | Keeping a policy-owned section in a text file | Replaces a marked section, migrates matching legacy lines, or appends a missing block while preserving other content. Creates a missing target and rejects malformed markers. | [`test_sync_managed_block.py`](../../tests/operations/test_sync_managed_block.py) |
| `synchronize_file` | Distributing a policy-owned file asset | Replaces the complete destination with the asset's exact bytes, creates missing parent directories, and can ensure the executable bit. | [`test_synchronize_file.py`](../../tests/operations/test_synchronize_file.py) |
| `ensure_exact` | Pinning one external GitHub target to one exact ref | Updates every matching action or reusable-workflow `uses: target@ref` in `.github/workflows/**/*.yml` and `.yaml` to the configured branch, tag, or full commit SHA. | [`test_ensure_github_ref.py`](../../tests/operations/test_ensure_github_ref.py) |
| `ensure_minimal` | Maintaining a minimum release for one external GitHub target | Resolves the lowest available semantic tag meeting the configured minimum, upgrades older tags and stale commit pins, and leaves branches unchanged. | [`test_ensure_github_ref.py`](../../tests/operations/test_ensure_github_ref.py) |
| `ensure_minimum_version` | Maintaining a simple version file such as `.bazelversion` | Replaces a lower `major.minor.patch` value; equal or higher versions and missing files are compliant. | [`test_ensure_minimum_version.py`](../../tests/operations/test_ensure_minimum_version.py) |
| `remove_file` | Removing an obsolete file | Deletes an existing file; a missing file is compliant and directories are rejected. | [`test_remove_file.py`](../../tests/operations/test_remove_file.py) |
| `replace_regex` | Applying a narrow text substitution | Applies Python `re.sub` to a complete UTF-8 file or files matched by filename wildcards under a literal repository-relative parent directory; missing files, unmatched patterns, and non-matching patterns are compliant. | [`test_replace_regex.py`](../../tests/operations/test_replace_regex.py) |

All operations accept an optional `rationale`. When a change is needed, the
rationale is included with the generated change description.

## Common rules

- Operation paths are relative to the repository root unless the policy
  format explicitly describes a policy-local source asset.
- A `sync_managed_block` source is relative to its policy directory; its
  destination path remains relative to the consuming repository.
- A `synchronize_file` source is a policy-local asset and its destination path
  is relative to the consuming repository. Set `executable: true` when the
  synchronized asset must remain runnable as a program.
- Policies are evaluated for applicability first. A policy that does not match
  its `when` conditions makes no change.
- Operations are deterministic and idempotent: a compliant repository can be
  evaluated repeatedly without producing further changes.
- A policy gathers its changes before applying them, so files created by one
  operation are not visible to later operations in that same evaluation.
- Invalid or ambiguous input is rejected during policy loading or evaluation;
  operations do not silently guess at an unsupported file format.

## Related documentation

- [Policy format reference](../../docs/reference/policy-format.md) — complete
  operation schemas and semantics.
- [Documentation index](../../docs/README.md) — tutorials, how-to guides,
  reference pages, and explanations.
- [Run a policy](../../docs/how-to/run-a-policy.md) — plan and apply a policy.
- [Bundled policy overview](../../policies/README.md) — policies shipped with the
  repository and their intended lifecycle.
