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

"""Format module reports for the terminal, GitHub Actions, and release notes."""

import re
from urllib.parse import quote

from .history import Commit, ModuleReport

# A trailing pull request reference, as GitHub appends to squash merges.
PR_REFERENCE = re.compile(r"\(#([1-9][0-9]*)\)$")

# GitHub rejects step summaries above 1 MiB. Leave room for other steps.
SUMMARY_LIMIT_BYTES = 900_000

# GitHub rejects release bodies above 125,000 characters.
NOTES_LIMIT_CHARS = 120_000

STATUS_HEADER = ("Module", "Latest release", "Comparison base", "Status")


def markdown_text(value: str) -> str:
    """Escape characters that Markdown would render as formatting.

    A zero-width space follows every ``@``, so that commit subjects do not
    mention GitHub users. A backslash escape would not prevent that. A
    leading ``#``, ``+``, ``-``, or ``1.`` is escaped as well, because it
    would turn a list item into a heading or a nested list. Leading
    whitespace is removed, because it could start a code block.
    """
    escaped = re.sub(r"([\\`*_[\]<>~|])", r"\\\1", value.lstrip())
    escaped = escaped.replace("@", "@\u200b")
    return re.sub(r"^([0-9]*)([#+\-.)])", r"\1\\\2", escaped)


def commit_list(
    commits: list[Commit], repository_url: str, *, link_commits: bool
) -> str:
    """Format commits as a Markdown list with linked pull requests.

    Args:
        commits: Commits to list, in the given order.
        repository_url: Web URL of the repository, for the links.
        link_commits: Prefix each item with a link to its commit. Release
            notes omit it, because GitHub shows the compared commits itself.
    """
    lines: list[str] = []
    for commit in commits:
        match = PR_REFERENCE.search(commit.subject)
        if match:
            pull_request = f"[#{match[1]}]({repository_url}/pull/{match[1]})"
            subject = (
                f"{markdown_text(commit.subject[: match.start()])}({pull_request})"
            )
        else:
            subject = markdown_text(commit.subject)
        if link_commits:
            commit_link = f"[{commit.sha[:7]}]({repository_url}/commit/{commit.sha})"
            subject = f"{commit_link} {subject}"
        lines.append(f"- {subject}")
    return "\n".join(lines) + "\n"


def release_notes(commits: list[Commit], repository_url: str) -> str:
    """Format the commits of a release as Markdown release notes.

    Commits beyond GitHub's size limit for release bodies are omitted.

    Args:
        commits: Commits to list, in the given order.
        repository_url: Web URL of the repository, for the links.
    """
    notes = commit_list(commits, repository_url, link_commits=False)
    if len(notes) <= NOTES_LIMIT_CHARS:
        return notes
    else:
        # Cut after the last complete list item that fits.
        kept = notes[: notes.rfind("\n", 0, NOTES_LIMIT_CHARS) + 1]
        return f"{kept}\nFurther commits are omitted because of GitHub's size limit.\n"


def status_text(reports: list[ModuleReport], head: str, warning: str) -> str:
    """Format the status report for the terminal.

    Args:
        reports: Reports to show, one per module.
        head: Commit the reports were created for.
        warning: Optional warning shown below the table.
    """
    rows = [STATUS_HEADER] + [
        (
            report.module,
            report.previous_tag or "—",
            report.comparison_tag or "—",
            report.status,
        )
        for report in reports
    ]
    # Pad every column to its widest value.
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    lines = [
        "  ".join(
            value.ljust(width) for value, width in zip(row, widths, strict=True)
        ).rstrip()
        for row in rows
    ]
    lines.extend(["", f"Commits through {head[:7]}."])
    if warning:
        lines.append(warning)
    for report in reports:
        if report.commits:
            lines.extend(["", report.module])
            lines.extend(
                f"  {commit.sha[:7]} {commit.subject}" for commit in report.commits
            )
    return "\n".join(lines)


def status_summary(
    reports: list[ModuleReport],
    repository_url: str,
    head: str,
    warning: str,
) -> str:
    """Format the status report as Markdown for a GitHub Actions step summary.

    Commit lists that would exceed the summary size limit are omitted and
    replaced by a pointer to the step log, which has the full report.

    Args:
        reports: Reports to show, one per module.
        repository_url: Web URL of the repository, for the links.
        head: Commit the reports were created for.
        warning: Optional warning shown below the table.
    """
    lines = [
        "## Monorepo release",
        "",
        f"Commits through [{head[:7]}]({repository_url}/commit/{head}).",
        "",
        f"| {' | '.join(STATUS_HEADER)} |",
        "| --- | --- | --- | --- |",
    ]
    for report in reports:
        release = "—"
        if tag := report.previous_tag:
            tag_url = f"{repository_url}/releases/tag/{quote(tag, safe='')}"
            release = f"[{markdown_text(tag)}]({tag_url})"
        module = markdown_text(report.module)
        comparison = markdown_text(report.comparison_tag or "—")
        lines.append(f"| {module} | {release} | {comparison} | {report.status} |")
    if warning:
        lines.extend(["", warning])
    summary = "\n".join(lines) + "\n"
    for report in (report for report in reports if report.commits):
        commits = commit_list(report.commits, repository_url, link_commits=True)
        section = f"\n### {markdown_text(report.module)}\n\n{commits}"
        if len((summary + section).encode()) > SUMMARY_LIMIT_BYTES:
            summary += "\nAdditional commits are available in the step log.\n"
            break
        summary += section
    return summary
