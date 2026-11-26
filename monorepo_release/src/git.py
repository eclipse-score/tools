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

"""Run Git commands and bring the local release history up to date."""

import subprocess
from pathlib import Path


def git(root: Path, *arguments: str) -> str:
    """Run a Git command in a repository.

    Args:
        root: Repository directory, passed to ``git -C``.
        *arguments: Git subcommand and its arguments.

    Returns:
        Standard output without leading or trailing whitespace. NUL
        separators from ``-z`` output are kept.

    Raises:
        subprocess.CalledProcessError: Git failed. ``stderr`` holds its message.
    """
    # --no-optional-locks skips optional writes, such as refreshing the index
    # during `git status`, so a read-only report never competes for locks.
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(root), *arguments],
        check=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    ).stdout.strip()


def is_shallow(root: Path) -> bool:
    """Return whether the checkout lacks part of its commit history."""
    return git(root, "rev-parse", "--is-shallow-repository") == "true"


def fetch(root: Path, *target: str, config: tuple[str, ...] = ()) -> None:
    """Fetch all tags and, for a shallow checkout, the full history.

    Release comparisons need every tag and every commit since the last
    release, which CI checkouts usually omit.

    Args:
        root: Repository directory.
        *target: Optional remote URL and refspecs. Without them, Git uses the
            remote that the current branch tracks.
        config: Extra ``-c NAME=VALUE`` options, placed before ``fetch``.

    Raises:
        subprocess.CalledProcessError: The fetch failed.
        ValueError: The checkout is still shallow after the fetch.
    """
    shallow = is_shallow(root)
    git(
        root,
        *config,
        "fetch",
        "--tags",
        # Override fetch.prune/fetch.pruneTags settings. Local-only tags
        # still count as release history.
        "--no-prune",
        "--no-recurse-submodules",
        *(("--unshallow",) if shallow else ()),
        *target,
    )
    if shallow and is_shallow(root):
        raise ValueError("Fetch the full Git history before comparing releases.")


def reachable_tags(root: Path, revision: str) -> list[str]:
    """Return the names of all tags whose commit is an ancestor of ``revision``."""
    # Plumbing output, unlike `git tag`, ignores `column.ui` and similar settings.
    return git(
        root,
        "for-each-ref",
        f"--merged={revision}",
        "--format=%(refname:strip=2)",
        "refs/tags/",
    ).splitlines()
