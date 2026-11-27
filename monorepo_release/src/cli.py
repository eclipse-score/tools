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

"""Command-line entry point for Monorepo Release."""

import argparse
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast
from urllib.parse import quote

from .git import fetch, git, reachable_tags
from .github import draft_release
from .history import module_report
from .modules import read_modules
from .reporting import status_summary, status_text


def show_status(root: Path) -> None:
    """Print the unreleased changes of every module at the local ``HEAD``.

    In GitHub Actions, the report is also appended to the step summary.

    Args:
        root: Top-level directory of the checkout.
    """
    head = git(root, "rev-parse", "--verify", "HEAD")
    # Read the configuration before the fetch, so an invalid configuration
    # fails without network access.
    modules = read_modules(root, head)
    fetch(root, revision=head)
    tags = reachable_tags(root, head)
    reports = [
        module_report(root, head, tags, module, paths)
        for module, paths in modules.items()
    ]

    warning = ""
    if git(root, "status", "--porcelain"):
        warning = "Warning: uncommitted and untracked changes are excluded from the comparison."
    print(status_text(reports, head, warning))

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    repository = os.environ.get("GITHUB_REPOSITORY")
    if summary and repository:
        server = os.environ.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
        repository_url = f"{server}/{quote(repository, safe='/')}"
        with Path(summary).open("a", encoding="utf-8") as file:
            _ = file.write(status_summary(reports, repository_url, head, warning))


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line.

    Args:
        argv: Arguments without the program name. Defaults to ``sys.argv``.

    Returns:
        Exit status: ``0`` on success, ``1`` on a runtime error. Invalid
        arguments exit with ``2`` through ``argparse``.
    """
    parser = argparse.ArgumentParser(prog="monorepo-release")
    commands = parser.add_subparsers(dest="command", required=True)
    _ = commands.add_parser("status", help="Show unreleased changes by module.")
    draft = commands.add_parser("draft", help="Create a GitHub release draft.")
    _ = draft.add_argument("module", help="Module name used in release tags.")
    _ = draft.add_argument(
        "--repo",
        metavar="[HOST/]OWNER/REPO",
        help="Target repository (defaults to the GitHub CLI selection for this checkout).",
    )
    _ = draft.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the proposed tag, target commit, and release notes without creating a draft.",
    )
    args = parser.parse_args(argv)

    try:
        # Work on the whole checkout, even when called from a subdirectory.
        root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel"))
        if args.command == "status":
            show_status(root)
        else:
            print(
                draft_release(
                    root,
                    cast(str, args.module),
                    repo=cast(str | None, args.repo),
                    dry_run=cast(bool, args.dry_run),
                )
            )
    except subprocess.CalledProcessError as error:
        # Show the message of the failed git or gh command, not a traceback.
        detail = cast(str, error.stderr).strip()
        print(f"monorepo-release: {detail or error}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"monorepo-release: {error}", file=sys.stderr)
        return 1
    else:
        return 0
