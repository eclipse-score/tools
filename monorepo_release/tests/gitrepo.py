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

"""Helpers that build Git repositories for the end-to-end tests."""

from pathlib import Path

from monorepo_release.src.git import git

REPOSITORY_URL = "https://github.com/example/monorepo"

LABELER = """\
bazel.yml:
  - changed-files:
      - any-glob-to-any-file:
          - .github/workflows/bazel.yml
          - ".github/actions/_setup-*/**"
docs:
  - changed-files:
      - any-glob-to-any-file: "docs/**"
"""


def commit(
    root: Path, subject: str, files: dict[str, str] | None = None, *, body: str = ""
) -> str:
    """Write ``files``, commit all changes, and return the commit SHA."""
    for name, contents in (files or {}).items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        _ = file.write_text(contents, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "--quiet", "-m", subject, *(["-m", body] if body else []))
    return git(root, "rev-parse", "HEAD")


def clone(source: Path, target: Path, *options: str) -> Path:
    """Clone ``source`` into ``target`` and return ``target``."""
    git(source.parent, "clone", "--quiet", *options, source.as_uri(), str(target))
    return target


def table_rows(output: str) -> list[str]:
    """Return the output lines with runs of whitespace collapsed to one space."""
    return [" ".join(line.split()) for line in output.splitlines()]


def listed_subjects(output: str, module: str) -> list[str]:
    """Return the commit subjects that ``status`` lists below a module heading."""
    lines = output.splitlines()
    start = lines.index(module) + 1
    subjects: list[str] = []
    for line in lines[start:]:
        if not line.startswith("  "):
            break
        subjects.append(line.split(" ", 3)[3])
    return subjects
