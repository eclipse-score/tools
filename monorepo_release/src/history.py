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

"""Compare the Git history of a module with its latest release."""

import re
from dataclasses import dataclass
from pathlib import Path

from .git import git
from .versions import (
    INITIAL_VERSION,
    ReleaseBump,
    bump_version,
    latest_stable_tag,
    module_tag,
    release_bump,
    tag_version,
)


@dataclass(frozen=True)
class Commit:
    """A commit that touched a module."""

    sha: str
    subject: str
    body: str

    @property
    def bump(self) -> ReleaseBump:
        """Version bump that this commit requires."""
        return release_bump(self.subject, self.body)


@dataclass(frozen=True)
class ModuleReport:
    """Unreleased changes of one module.

    Attributes:
        module: Module name, used as the tag prefix.
        previous_tag: Latest stable module release, such as ``bazel/v1.2.3``.
        comparison_tag: Tag the history is compared with. This is
            ``previous_tag`` if it exists, else the latest repository tag,
            such as ``v1.2.3``.
        commits: Release-relevant commits after ``comparison_tag``, newest
            first. Maintenance commits are excluded.
        is_new: The module has no release yet and its files do not exist
            at ``comparison_tag``.
    """

    module: str
    previous_tag: str | None
    comparison_tag: str | None
    commits: list[Commit]
    is_new: bool

    @property
    def status(self) -> str:
        """Status shown in reports, as documented in ``docs/reference.md``."""
        if self.is_new:
            return "New"
        elif self.comparison_tag is None:
            return "Unreleased"
        elif self.commits:
            return "Changed"
        else:
            return "Unchanged"

    @property
    def next_tag(self) -> str | None:
        """Tag for the next release, or ``None`` if nothing needs releasing."""
        if not self.commits:
            return None
        elif self.previous_tag is None:
            # A repository tag only marks where the comparison starts. Each
            # module begins its own version sequence.
            return module_tag(self.module, INITIAL_VERSION)
        else:
            version = tag_version(self.previous_tag, module=self.module)
            assert version is not None, self.previous_tag
            bump = max(commit.bump for commit in self.commits)
            return module_tag(self.module, bump_version(version, bump))


def module_report(
    root: Path, head: str, tags: list[str], module: str, paths: list[str]
) -> ModuleReport:
    """Collect the unreleased changes of a module.

    Args:
        root: Repository directory.
        head: Commit that the release would be created from.
        tags: Tags reachable from ``head``. Unreachable tags belong to other
            branches and must not serve as a comparison base.
        module: Module name.
        paths: Path patterns of the module.
    """
    previous_tag = latest_stable_tag(tags, module=module)
    comparison_tag = previous_tag or latest_stable_tag(tags)
    matcher = paths_regex(paths)
    # Without a comparison tag, the entire history up to `head` is unreleased.
    revisions = f"refs/tags/{comparison_tag}..{head}" if comparison_tag else head
    commits = [
        commit
        for commit in matching_commits(root, revisions, paths, matcher)
        if commit.bump is not ReleaseBump.NONE
    ]
    is_new = (
        previous_tag is None
        and comparison_tag is not None
        and not has_matching_files(root, f"refs/tags/{comparison_tag}", matcher)
        and has_matching_files(root, head, matcher)
    )
    return ModuleReport(module, previous_tag, comparison_tag, commits, is_new)


def matching_commits(
    root: Path, revisions: str, paths: list[str], matcher: re.Pattern[str]
) -> list[Commit]:
    """Return non-merge commits in ``revisions`` that change a matching file.

    Git pathspecs preselect the commits, because Git prunes unrelated history
    much faster. They are not exact, though: an exact file pathspec also
    matches files below a directory of the same name. ``matcher`` therefore
    checks each changed file again.
    """
    history = git(
        root,
        "log",
        "-z",
        # Each commit starts with an empty field, followed by SHA, subject,
        # and body. Bodies may contain newlines, but never NUL.
        "--format=%x00%H%x00%s%x00%b",
        "--name-only",
        # Squash-merged pull requests are the unit of change. Merge commits
        # would duplicate the commits they merge.
        "--no-merges",
        # A rename must count for both the old and the new path.
        "--no-renames",
        # Keep the output machine-readable regardless of user configuration.
        "--no-notes",
        "--no-follow",
        "--no-show-signature",
        # List the files of a root commit, which has no parent to diff with.
        "--root",
        revisions,
        "--",
        *(f":(glob){path}" for path in paths),
    )
    commits: list[Commit] = []
    # Fields after the leading separator: SHA, subject, body, the changed
    # files, then an empty field before the next commit. Git separates the
    # body from the first file name with a newline.
    fields = iter(history.split("\0")[1:])
    for sha in fields:
        commit = Commit(sha, subject=next(fields), body=next(fields))
        path = next(fields).removeprefix("\n")
        matched = False
        while path:
            matched = matched or matcher.fullmatch(path) is not None
            path = next(fields, "")
        if matched:
            commits.append(commit)
    return commits


def has_matching_files(root: Path, revision: str, matcher: re.Pattern[str]) -> bool:
    """Return whether any file at ``revision`` matches the module paths."""
    paths = git(root, "ls-tree", "-r", "-z", "--name-only", revision)
    return any(matcher.fullmatch(path) for path in paths.split("\0") if path)


def paths_regex(paths: list[str]) -> re.Pattern[str]:
    """Compile path patterns into one regular expression for whole file paths."""
    # DOTALL lets a trailing `**` match newlines, which Git permits in file
    # names. `[^/]` for `*` matches them anyway.
    return re.compile("|".join(path_regex(path) for path in paths), re.DOTALL)


def path_regex(path: str) -> str:
    """Translate a path pattern into a regular expression.

    ``*`` matches within one path segment, including leading dots. ``**`` as
    a segment matches zero or more directories, or any remainder at the end.
    ``modules.is_supported_path`` rejects every other glob syntax.
    """
    segments = path.split("/")
    parts: list[str] = []
    for index, segment in enumerate(segments):
        last = index == len(segments) - 1
        if segment == "**" and last:
            parts.append(".*")
        elif segment == "**":
            # Includes its own trailing slash, so zero directories also match.
            parts.append("(?:[^/]+/)*")
        else:
            parts.append(re.escape(segment).replace(r"\*", "[^/]*"))
            if not last:
                parts.append("/")
    return "".join(parts)
