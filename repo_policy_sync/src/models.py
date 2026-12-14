# *******************************************************************************
# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# See the NOTICE file(s) distributed with this work for additional
# information regarding copyright ownership.
#
# This program and the accompanying materials are made available under the
# terms of the Apache License Version 2.0 which is available at
# https://www.apache.org/licenses/LICENSE-2.0
#
# SPDX-License-Identifier: Apache-2.0
# *******************************************************************************

"""Domain models for policies and evaluated changes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from repo_cache import Repository as Repository


def policy_branch_slug(policy_id: str) -> str:
    """Normalize a policy identifier to the branch-name component it owns."""

    slug = "".join(
        character if character.isalnum() else "-" for character in policy_id.lower()
    )
    return "-".join(part for part in slug.split("-") if part)


@dataclass(frozen=True)
class BazelDependencyCondition:
    """A comparison against one direct bzlmod dependency version."""

    module_name: str
    operator: str
    version: tuple[int, int, int]


@dataclass(frozen=True)
class BazelCondition:
    """A condition on direct bzlmod dependencies."""

    # The first group is required in full; the second group provides alternatives.
    direct_module_dependencies: tuple[str, ...]
    any_direct_module_dependencies: tuple[str, ...] = ()
    any_direct_module_conditions: tuple[BazelDependencyCondition, ...] = ()


@dataclass(frozen=True)
class FileContainsCondition:
    """A condition requiring a file to match a regular expression."""

    path: Path
    pattern: str


@dataclass(frozen=True)
class FileContainsAnyCondition:
    """A condition requiring at least one file to match a regular expression."""

    conditions: tuple[FileContainsCondition, ...]


@dataclass(frozen=True)
class FileExistsCondition:
    """A condition requiring a repository-relative file to exist."""

    path: Path


@dataclass(frozen=True)
class EnsureLine:
    path: Path
    line: str
    replace_lines: tuple[str, ...]
    replace_line_globs: tuple[str, ...] = ()
    rationale: str | None = None


@dataclass(frozen=True)
class AppendToLine:
    """Append one whitespace-separated token to every line that matches a glob."""

    path: Path
    token: str
    line_globs: tuple[str, ...]
    line: str
    comment_prefix: str | None = None
    rationale: str | None = None


@dataclass(frozen=True)
class SyncManagedBlock:
    """Synchronize a policy-local text block bounded by exact marker lines."""

    path: Path
    source_root: Path
    source_file: Path
    marker: str
    replace_lines: tuple[str, ...]
    replace_line_globs: tuple[str, ...] = ()
    rationale: str | None = None


@dataclass(frozen=True)
class SynchronizeFile:
    """Copy a policy-local file asset to a repository-relative destination."""

    path: Path
    source_root: Path
    source_file: Path
    executable: bool = False
    rationale: str | None = None


@dataclass(frozen=True)
class RemoveFile:
    path: Path
    rationale: str | None = None


@dataclass(frozen=True)
class ReplaceRegex:
    path: Path
    pattern: str
    replacement: str
    rationale: str | None = None


@dataclass(frozen=True)
class EnsureMinimumVersion:
    path: Path
    minimum_version: str
    rationale: str | None = None


@dataclass(frozen=True)
class EnsureExactGitHubRef:
    """Ensure every use of one external GitHub target points at one ref."""

    target: str
    ref: str
    rationale: str | None = None


@dataclass(frozen=True)
class EnsureMinimalGitHubRef:
    """Ensure GitHub target tags and commit pins meet a minimum release."""

    target: str
    minimum_version: str
    rationale: str | None = None


@dataclass(frozen=True)
class ValueReference:
    """A reference to a named value derived by the containing policy."""

    name: str


@dataclass(frozen=True)
class DockerfileImageVersionSource:
    """A Dockerfile image tag used as a policy value source."""

    dockerfile: Path
    image: str


@dataclass(frozen=True)
class ValueBinding:
    """Bind a policy-local name to a derived value source."""

    name: str
    source: DockerfileImageVersionSource


@dataclass(frozen=True)
class ValueExistsCondition:
    """A condition requiring a named policy value to be available."""

    name: str


@dataclass(frozen=True)
class EnsureBazelDependency:
    """Ensure a direct bzlmod dependency exists at a configured version."""

    module_file: Path
    module_name: str
    version: str | ValueReference
    rationale: str | None = None


@dataclass(frozen=True)
class EnsureBazelDependencyDevDependency:
    """Ensure the ``dev_dependency`` setting of a direct bzlmod dependency."""

    module_name: str
    dev_dependency: bool
    rationale: str | None = None


EnsureOperation = (
    EnsureLine
    | AppendToLine
    | SyncManagedBlock
    | SynchronizeFile
    | RemoveFile
    | ReplaceRegex
    | EnsureMinimumVersion
    | EnsureExactGitHubRef
    | EnsureMinimalGitHubRef
    | EnsureBazelDependency
    | EnsureBazelDependencyDevDependency
)


@dataclass(frozen=True)
class AfterApplyCommand:
    """A command to run after a policy has changed a repository."""

    command: tuple[str, ...]
    when_file_exists: Path
    description: str
    when_path_changed: Path | None = None


@dataclass(frozen=True)
class Policy:
    id: str
    title: str
    description: str | None
    bazel_condition: BazelCondition | None
    ensure: tuple[EnsureOperation, ...]
    after_apply: tuple[AfterApplyCommand, ...] = ()
    file_exists_condition: FileExistsCondition | None = None
    file_contains_condition: FileContainsCondition | None = None
    file_contains_any_condition: FileContainsAnyCondition | None = None
    legacy_names: tuple[str, ...] = ()
    values: tuple[ValueBinding, ...] = ()
    value_exists_condition: ValueExistsCondition | None = None


@dataclass(frozen=True)
class Change:
    path: Path
    description: str
    rationale: str | None = None


@dataclass(frozen=True)
class Evaluation:
    applies: bool
    changes: tuple[Change, ...]

    @property
    def compliant(self) -> bool:
        return self.applies and not self.changes
