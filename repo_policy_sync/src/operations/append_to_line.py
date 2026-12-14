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

"""The append_to_line operation."""

from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from ..errors import PolicyError, RepoPolicySyncError
from ..github import GitHubResolver
from ..models import Change, EnsureOperation, AppendToLine
from ._validation import (
    expect_keys,
    optional_string,
    required_string,
    safe_relative_path,
    string_list,
    validate_repository_path,
)


class AppendToLineOperation:
    operation_type = "append_to_line"
    operation_class = AppendToLine

    def parse(self, raw: dict[str, Any], source: Path) -> AppendToLine:
        expect_keys(
            raw,
            {
                "type",
                "path",
                "token",
                "line_globs",
                "line",
                "comment_prefix",
                "rationale",
            },
            source,
        )
        token = required_string(raw, "token", source)
        if len(token.split()) != 1 or token != token.strip():
            raise PolicyError(f"policy {source}: token must not contain whitespace")
        line_globs = string_list(raw.get("line_globs"), "line_globs", source)
        if not line_globs:
            raise PolicyError(f"policy {source}: line_globs must not be empty")
        operation = AppendToLine(
            path=safe_relative_path(required_string(raw, "path", source), source),
            token=token,
            line_globs=line_globs,
            line=required_string(raw, "line", source),
            comment_prefix=optional_string(raw, "comment_prefix", source),
            rationale=optional_string(raw, "rationale", source),
        )
        # Why: a fallback line that the next run does not select or that
        # lacks the token makes every run append the line again.
        if not _is_target(operation.line, operation) or not _has_token(
            operation.line, operation
        ):
            raise PolicyError(
                f"policy {source}: line must match line_globs and contain token"
            )
        return operation

    def describe_changes(
        self,
        root: Path,
        operation: EnsureOperation,
        *,
        organization: str | None = None,
        github_resolver: GitHubResolver | None = None,
    ) -> tuple[Change, ...]:
        assert isinstance(operation, AppendToLine)
        path = root / operation.path
        validate_repository_path(root, path)
        _validate_target(path, operation)
        lines = _read_lines(path)
        normalized = _normalized_lines(lines, operation)
        if normalized == lines:
            return ()
        extended = [
            line
            for line in lines
            if _is_target(line, operation) and not _has_token(line, operation)
        ]
        if extended:
            description = f"append {operation.token!r} to {', '.join(repr(line) for line in dict.fromkeys(extended))}"
        else:
            description = f"add {operation.line!r}"
        return (Change(operation.path, description, operation.rationale),)

    def apply(
        self,
        root: Path,
        operation: EnsureOperation,
        *,
        organization: str | None = None,
        github_resolver: GitHubResolver | None = None,
    ) -> None:
        assert isinstance(operation, AppendToLine)
        path = root / operation.path
        validate_repository_path(root, path)
        _validate_target(path, operation)
        lines = _read_lines(path)
        normalized = _normalized_lines(lines, operation)
        if normalized == lines:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(normalized) + "\n", encoding="utf-8")


def _normalized_lines(lines: list[str], operation: AppendToLine) -> list[str]:
    """Return the lines with the token appended to each selected line.

    When no line is selected, the configured line is appended.
    """

    if not any(_is_target(line, operation) for line in lines):
        return [*lines, operation.line]
    normalized: list[str] = []
    for line in lines:
        if _is_target(line, operation) and not _has_token(line, operation):
            _reject_inline_comment(line, operation)
            line = f"{line.rstrip()} {operation.token}"
        normalized.append(line)
    return normalized


def _is_target(line: str, operation: AppendToLine) -> bool:
    """Return True if the line is not a comment and matches a glob."""

    prefix = operation.comment_prefix
    if prefix is not None and line.lstrip().startswith(prefix):
        return False
    return any(fnmatchcase(line, pattern) for pattern in operation.line_globs)


def _has_token(line: str, operation: AppendToLine) -> bool:
    """Return True if the token is a whitespace-separated word before a comment."""

    return operation.token in _content(line, operation).split()


def _content(line: str, operation: AppendToLine) -> str:
    """Return the part of the line before an inline comment."""

    prefix = operation.comment_prefix
    return line if prefix is None else line.split(prefix, 1)[0]


def _reject_inline_comment(line: str, operation: AppendToLine) -> None:
    # Why: a token after an inline comment is part of the comment. The file
    # then looks changed, but the token has no effect.
    if _content(line, operation) != line:
        raise RepoPolicySyncError(
            f"{operation.path}: cannot append {operation.token!r} to {line!r} "
            "because the line has an inline comment"
        )


def _read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _validate_target(path: Path, operation: AppendToLine) -> None:
    if path.exists() and not path.is_file():
        raise RepoPolicySyncError(f"{operation.path} must be a file")
