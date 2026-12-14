<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# Policy format reference

Each bundled policy has its own directory:

```text
policies/
  example-policy/
    policy.yml
    example-case/
      MODULE.bazel
      _expected.patch
```

`policy.yml` is the policy definition. Each example case contains an input
repository tree directly in its directory and a Git patch in `_expected.patch`,
using repository-relative paths with `a/` and `b/` prefixes. The patch can modify,
create, or delete files; an empty patch specifies no changes. The fixture test
excludes the root-level `_expected.patch` from the input, applies the real policy,
and compares the complete result with a separate input copy transformed by
`git apply --no-index --allow-empty`.
It also confirms that the expected tree is already compliant. Running these
tests requires Git. Keep cases small and name them for the behavior they show.

The policy directory is scanned recursively for `policy.yml` files. Every
policy must use the directory layout above so its directory name can provide
its ID.

See the [bundled policy overview](../../policies/README.md) for the policies
shipped with this repository and their intended lifecycle.

## Policy schema

```yaml
title: "chore(docs): remove legacy score_docs_as_code configuration"
description: Replace legacy documentation configuration.
legacy_names: [old-policy-name]

values:
  devcontainer_version:
    type: dockerfile_image_version
    dockerfile: .devcontainer/Dockerfile
    image: ghcr.io/eclipse-score/devcontainer

when:
  bazel:
    direct_module_dependencies: [score_docs_as_code]

ensure:
  - type: ensure_line
    path: .gitignore
    line: _build
    replace_line_globs: ["*_build*"]
    rationale: Legacy generated-build entries are no longer used.

  - type: remove_file
    path: docs/ubproject.toml
```

`title` and a non-empty `ensure` list are required. `description`,
`legacy_names`, `values`, and `when` are optional. `legacy_names` is a list of
former policy IDs whose pull-request markers are still recognized for this policy.
Pull requests are located through the `repo-policy-sync` label and then matched
by marker, so this also supports historical branch names and the former
`repo-sync` marker format. New pull requests use the current directory name
and marker.
Paths must be non-empty and
repository-relative; absolute paths and paths containing `..` are rejected.

The policy directory name is the current, stable policy ID. It determines the
policy-owned branch name and pull-request marker. When a policy is renamed,
list the former directory name in `legacy_names` so an existing policy branch
or pull request can be updated in place.

IDs are normalized to lowercase branch slugs by replacing non-alphanumeric
characters with hyphens. The loaded policy catalogue must not contain two
different IDs with the same normalized slug (for example, `foo_bar` and
`foo-bar`).

`values` defines named, policy-local values derived from repository files.
Value names use lower snake case. The currently supported source type,
`dockerfile_image_version`, extracts one `FROM image:vX.Y.Z` tag and exposes
the numeric `X.Y.Z` version. Operations can consume a value explicitly with
`version: {ref: value_name}`. References are resolved after ordinary `when`
conditions match and before operations are evaluated or applied; they are not
string interpolation and are not shared between policies.

## Follow-up commands

`after_apply` runs a command after the policy has changed a repository. Each
command runs only when its `when_file_exists` path exists. Commands are lists,
not shell strings, and run from the repository root. Their conditional file is
included in the planned changes and commit, so generated files can be reviewed
in the policy pull request.

```yaml
after_apply:
  - command: [bazel, mod, deps]
    when_file_exists: MODULE.bazel.lock
    when_path_changed: MODULE.bazel
    description: Regenerate MODULE.bazel.lock with `bazel mod deps`.
```

`when_path_changed` is optional. When present, the command is planned and run
only if the policy changed that repository-relative path. This avoids
regenerating derived files after unrelated policy changes. Forced follow-up
commands still run when their conditional file exists.

Follow-up commands inherit the runner's environment and home directory,
including authentication and tool configuration. Interactive Git prompts are
disabled. Commands can execute arbitrary repository code with the runner's
permissions and credentials, so apply mode requires trusted target repositories.

## Conditions

`when.file_exists` requires one repository-relative file to exist.

`when.bazel.direct_module_dependencies` requires every listed module to be a
direct `bazel_dep(name = "…")` declaration in `MODULE.bazel`, or to match the
repository's own `module(name = "…")` declaration. The optional
`when.bazel.any_direct_module_dependencies` field requires at least one listed
module to match either form, which is useful during module renames. Version
comparisons below apply only to direct `bazel_dep` declarations because the
repository's own module declaration has no dependency version.

The optional `when.bazel.any_direct_module_conditions` field accepts a
non-empty list of version comparisons such as
`score_platform < 0.7.0`. The list is combined with OR: one matching
condition is enough. Supported operators are `<`, `<=`, `==`, `!=`, `>=`, and
`>`, and versions must use `major.minor.patch` form.

```yaml
when:
  bazel:
    direct_module_dependencies: [score_platform, score_docs_as_code]
    any_direct_module_dependencies: [score_process, score_process_description]
    any_direct_module_conditions:
      - score_platform < 0.7.0
      - score_docs_as_code < 8.0.0
      - score_process_description < 2.1.1
```

`when.file_contains` requires a repository-relative UTF-8 text file to match a
Python regular expression. It accepts `path` and `pattern` fields. Multiple
conditions are combined with AND; `when.file_contains_any` accepts a non-empty
list of the same conditions and matches when at least one does. A path may also
contain `*`, `?`, or `[` glob syntax; for example, `**/BUILD` checks every
matching file. A repository that does not match is neither an error nor a
change.

`when.value_exists` requires a named value from `values` to be available. For a
`dockerfile_image_version` source, this means the source file contains exactly
one matching `FROM image:vX.Y.Z` instruction. Value source availability is
checked as part of the policy conditions; the value is materialized for
operation fields only after the policy matches.

## Built-in operations

The [built-in operations catalogue](../../src/operations/README.md) provides a
quick overview of every supported operation. This section remains the
authoritative reference for their schemas and detailed behavior.

Every operation accepts an optional `rationale` string. When that operation
changes a repository, the generated pull request renders the rationale as a
nested bullet below the corresponding change. Keep it concise and explain why
the change is safe or necessary.

### `ensure_line`

```yaml
- type: ensure_line
  path: .gitignore
  line: _build
  replace_lines: [/_build]
  replace_line_globs: ["*_build*"]
```

Ensures one exact UTF-8 text line occurs exactly once. It removes exact
`replace_lines`, whole-line glob matches from `replace_line_globs`, and
duplicates of `line`. It inserts the desired line at the first removed or
existing match; without one, it appends the line. A missing file is created.
Globs use `*`, `?`, and `[...]` and match complete raw lines; comments and
whitespace have no special meaning.

### `append_to_line`

```yaml
- type: append_to_line
  path: config.txt
  token: extra
  line_globs: ["targets: *"]
  line: "targets: extra"
  comment_prefix: "#"
```

Appends one whitespace-separated `token` to the end of every line that matches
one of the `line_globs` and does not contain the token yet. The operation
never removes or reorders content: `targets: a b` becomes
`targets: a b extra`. A line that already has the token as a complete word is
compliant; a longer word such as `extra-long` does not count. When no line
matches, the operation appends `line` to the file. A missing file is created
with `line`.

Globs use `*`, `?`, and `[...]` and match complete raw lines. `line` must
match one of the `line_globs` and contain `token`; otherwise each run would
append it again.

`comment_prefix` is optional. When it is set, lines that start with the prefix
are never selected, and text after the prefix does not count as tokens. A
selected line with an inline comment and no token is rejected, because a
token appended after the comment would be part of the comment. Without
`comment_prefix`, comments have no special meaning.

For example, to add an owner to a `CODEOWNERS` rule and keep the other
owners, use `path: .github/CODEOWNERS`, `token: "@my-org/admins"`,
`line_globs: ["/.github/ *"]`, `line: "/.github/ @my-org/admins"`, and
`comment_prefix: "#"`.

### `sync_managed_block`

```yaml
- type: sync_managed_block
  path: .gitignore
  source: docs-as-code-build-artifacts.gitignore
  marker: docs-as-code build artifacts
  replace_line_globs: ["*_build*", "*ubproject.toml*"]
```

Synchronizes a UTF-8 text asset from the policy directory into a bounded block
in a repository file. The source asset contains the block body only. The
operation derives the boundary lines as `# <marker>` and `# end <marker>`; each
must occur exactly once and the start line must precede the end line. A
partial, duplicate, or misordered pair is rejected. When the pair exists, only
its body is replaced and configured legacy lines are removed outside the
managed block.

When the destination does not exist, the operation creates it with the marked
block. For an existing destination without markers, matching `replace_lines`
or `replace_line_globs` entries are removed and the block is inserted at the
first match. If no legacy lines match, the block is appended while preserving
the existing content. The policy's `when` conditions determine which repositories
receive the block. `source` is relative to the policy directory and must resolve to a
regular UTF-8 file without escaping that directory; `path` is a
repository-relative destination.

### `synchronize_file`

```yaml
- type: synchronize_file
  path: .devcontainer/run-tool
  source: run-tool
  executable: true
```

Replaces the complete destination contents with the exact bytes from a
policy-local source asset. The source must be a file within the policy
directory; the repository-relative destination may be missing, in which case
its parent directories are created. When `executable` is `true`, the operation
ensures the owner execute bit is set on the destination. Group, other, and
non-execute permission bits are preserved. When omitted or `false`, it leaves
the destination's execute bits unchanged.

### `ensure_exact`

```yaml
- type: ensure_exact
  target: actions/checkout
  ref: 11bd719055c2f7a3f9e0f8c1e4f2a5b6c7d8e9f0
```

Updates every matching external action or reusable-workflow `uses:` reference
in workflow files under `.github/workflows/`. `target` uses the complete
external target before `@`, such as `actions/checkout`,
`eclipse-score/cicd-actions/setup-bazel-cache`, or
`eclipse-score/cicd-actions/.github/workflows/build.yml`. `ref` may be a
branch, tag, or complete 40-character commit SHA. The operation preserves
surrounding YAML formatting, quotes, and comments. Local actions and local
reusable workflows are outside this operation.

### `ensure_minimal`

```yaml
- type: ensure_minimal
  target: actions/setup-python
  minimum_version: v5.1
```

The operation obtains the target repository's tags through the authenticated
`gh api` client and selects the lowest semantic tag that satisfies
`minimum_version`. Older semantic tags are replaced with that tag. A complete
SHA is compared with the resolved tag commit through GitHub's commit comparison
API; an ancestor is updated to the resolved commit SHA, while an identical or
newer commit is left alone. Diverged commit histories are rejected because
their order is not unambiguous. Branches and other non-semantic refs are
intentionally unchanged. Repository tags and commit comparisons are cached for
the duration of one policy run. A policy can contain any number of
`ensure_exact` and `ensure_minimal` entries for actions or reusable workflows.

### `remove_file`

```yaml
- type: remove_file
  path: docs/obsolete.toml
```

Deletes a file when it exists. A missing file is compliant. The operation
refuses to delete a directory.

### `replace_regex`

```yaml
- type: replace_regex
  path: .github/workflows/*.yml
  pattern: ubuntu-latest
  replacement: ubuntu-24.04
```

Applies Python `re.sub` semantics to the complete UTF-8 text file: every
non-overlapping match is replaced, with no implicit flags. Use inline regex
flags such as `(?s)` when needed. Capture groups in `replacement` use `\1`
syntax; invalid replacement backreferences are rejected while the policy is
loaded. `path` may include filename wildcards (`*`, `?`, and `[]`) in its final
component; the parent directory is a literal repository-relative path. Each
matching file is evaluated independently and reported by its repository-relative
path. A missing file, unmatched pattern, no match, or replacement that produces
identical text is compliant. Prefer narrow patterns and cover every intended
layout with an executable example.

### `ensure_minimum_version`

```yaml
- type: ensure_minimum_version
  path: .bazelversion
  minimum_version: 8.8.2
```

Ensures an existing `major.minor.patch` version is at least the specified
numeric version. Lower versions are replaced with `minimum_version`; equal and
higher versions are unchanged. A missing file is compliant. A file containing
any other format is rejected so the policy cannot accidentally overwrite an
unknown version scheme.

### `ensure_bazel_dependency`

```yaml
- type: ensure_bazel_dependency
  module_file: MODULE.bazel
  module_name: score_devcontainer
  version: 1.9.0
```

Ensures that `module_file` contains one direct `bazel_dep` with the configured
module name and numeric version. Existing dependencies are left unchanged;
commented-out dependencies do not count. Duplicate dependencies and malformed
existing versions are rejected. The version may be a literal `X.Y.Z` string or
an explicit reference to a policy-local value source, for example
`version: {ref: devcontainer_version}`.

### `ensure_bazel_dependency_dev_dependency`

```yaml
- type: ensure_bazel_dependency_dev_dependency
  module_name: vsps_quality_packages
  dev_dependency: false
```

Ensures that one existing direct `bazel_dep` in the repository-root
`MODULE.bazel` has the configured development-only setting. The module file is
fixed because bzlmod declares repository dependencies in that conventional
root file. With `dev_dependency: true`, the operation adds the attribute when
it is missing and changes an explicit `False` to `True`. With
`dev_dependency: false`, it removes an explicit boolean `dev_dependency`
attribute, including an explicit `False`; an omitted attribute is the compliant
production form. Commented
calls and arguments do not count. Duplicate target dependencies or duplicate
`dev_dependency` arguments are rejected. The operation preserves the existing
argument order and formatting style as far as possible, and is idempotent. If
the named dependency is absent, the operation is compliant without making a
change; this allows one policy to govern a set of optional dependencies selected
by `when.bazel.any_direct_module_dependencies`.
