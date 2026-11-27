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

"""Create release drafts from a pinned snapshot of a GitHub repository.

All GitHub access goes through the GitHub CLI, which provides the
authentication and the default repository selection.
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .git import fetch, git, reachable_tags
from .history import ModuleReport, module_report
from .modules import read_modules
from .reporting import commit_list
from .versions import is_module_tag


@dataclass(frozen=True)
class Repository:
    """GitHub repository that receives the release.

    Attributes:
        name: ``OWNER/REPO``.
        branch: Default branch, which releases are created from.
        url: Web URL, such as ``https://github.com/OWNER/REPO``.
    """

    name: str
    branch: str
    url: str

    @property
    def host(self) -> str:
        """GitHub host, such as ``github.com`` or a GitHub Enterprise host."""
        return urlsplit(self.url).netloc


def gh(root: Path, *arguments: str, input_text: str | None = None) -> str:
    """Run a GitHub CLI command in the checkout.

    Args:
        root: Checkout directory. ``gh`` derives the default repository from it.
        *arguments: ``gh`` subcommand and its arguments.
        input_text: Text passed on standard input.

    Returns:
        Standard output without trailing newlines.

    Raises:
        subprocess.CalledProcessError: ``gh`` failed. ``stderr`` holds its message.
    """
    return subprocess.run(
        ["gh", *arguments],
        cwd=root,
        input=input_text,
        check=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    ).stdout.rstrip("\n")


def github_repository(root: Path, repo: str | None = None) -> Repository:
    """Resolve the target repository.

    Args:
        root: Checkout directory.
        repo: ``[HOST/]OWNER/REPO``. Defaults to the repository that
            ``gh repo view`` selects for the checkout.

    Raises:
        ValueError: The repository has no default branch or no HTTPS URL.
    """
    name, branch, url = gh(
        root,
        "repo",
        "view",
        "--json",
        "nameWithOwner,defaultBranchRef,url",
        "--jq",
        "[.nameWithOwner, .defaultBranchRef.name, .url] | @tsv",
        *(("--", repo) if repo is not None else ()),
    ).split("\t")
    parsed_url = urlsplit(url)
    if not branch or parsed_url.scheme != "https" or not parsed_url.netloc:
        raise ValueError("A GitHub repository with a default branch is required")
    return Repository(name, branch, url)


def existing_draft(root: Path, repository: Repository, module: str) -> str | None:
    """Return the URL of an unpublished draft release of the module, if any.

    Any tag of the module counts, so a draft that a maintainer turned into a
    pre-release, such as ``bazel/v1.3.0-rc.1``, still blocks a new draft.
    """
    rows = gh(
        root,
        "api",
        "--hostname",
        repository.host,
        "--paginate",
        f"repos/{repository.name}/releases?per_page=100",
        "--jq",
        ".[] | select(.draft) | [.tag_name, .html_url] | @tsv",
    )
    drafts = (row.split("\t") for row in rows.splitlines())
    return next(
        (url for tag, url in drafts if is_module_tag(tag, module)),
        None,
    )


def fetch_default_branch(root: Path, repository: Repository) -> str:
    """Fetch the default branch and all tags of the repository.

    The local branches and remote-tracking refs stay unchanged. Git
    authenticates through the GitHub CLI, so no further credential setup is
    needed.

    Returns:
        SHA of the fetched default branch commit.
    """
    fetch(
        root,
        f"{repository.url}.git",
        f"refs/heads/{repository.branch}",
        revision="FETCH_HEAD",
        config=(
            # The empty value clears configured helpers, so only gh is used.
            "-c",
            "credential.helper=",
            "-c",
            "credential.helper=!gh auth git-credential",
        ),
    )
    return git(root, "rev-parse", "--verify", "FETCH_HEAD")


def draft_release(
    root: Path, module: str, *, repo: str | None = None, dry_run: bool = False
) -> str:
    """Create a draft release for a module, unless one already exists.

    The draft is based on the current default branch of the target
    repository, not on the local checkout.

    Args:
        root: Checkout directory. Receives the fetched branch and tags.
        module: Module name from the labeler configuration.
        repo: ``[HOST/]OWNER/REPO``. Defaults to the ``gh`` selection.
        dry_run: Describe the draft instead of creating it.

    Returns:
        Text for the user: the draft URL, the existing draft, the preview, or
        a note that there is nothing to release.

    Raises:
        ValueError: The module is unknown or its next tag already exists.
        subprocess.CalledProcessError: A ``git`` or ``gh`` command failed.
    """
    repository = github_repository(root, repo)
    head = fetch_default_branch(root, repository)
    modules = read_modules(root, head)
    if module not in modules:
        choices = ", ".join(modules)
        raise ValueError(f"Unknown module {module!r}. Choose from: {choices}")

    # A maintainer may have edited the existing draft. Never replace it.
    if url := existing_draft(root, repository, module):
        return f"Existing draft for {module}: {url}"
    else:
        tags = reachable_tags(root, head)
        report = module_report(root, head, tags, module, modules[module])
        return create_draft(root, repository, head, report, dry_run=dry_run)


def create_draft(
    root: Path,
    repository: Repository,
    head: str,
    report: ModuleReport,
    *,
    dry_run: bool,
) -> str:
    """Create or preview the draft for a module report.

    See ``draft_release`` for the arguments and the result.
    """
    comparison_base = f"Comparison base: {report.comparison_tag or 'full history'}"
    next_tag = report.next_tag
    if next_tag is None:
        message = f"No changes to draft for {report.module}."
        return f"{message}\n{comparison_base}" if dry_run else message
    elif git(root, "tag", "--list", next_tag):
        # GitHub ignores --target if the tag exists, so the draft would point
        # at an unrelated commit.
        raise ValueError(f"Tag {next_tag} already exists outside the release history")
    elif dry_run:
        notes = commit_list(report.commits, repository.url, link_commits=False)
        return (
            f"Repository: {repository.url}\n"
            f"Tag: {next_tag}\n"
            f"Target: {repository.branch} @ {head}\n"
            f"{comparison_base}\n\n"
            f"{notes.rstrip()}"
        )
    else:
        notes = commit_list(report.commits, repository.url, link_commits=False)
        return gh(
            root,
            "release",
            "create",
            "--repo",
            f"{repository.host}/{repository.name}",
            "--draft",
            # Pin the exact commit the notes were computed for. The default
            # branch may move before a maintainer publishes the draft.
            "--target",
            head,
            "--title",
            next_tag,
            "--notes-file",
            "-",
            "--",
            next_tag,
            input_text=notes,
        )
