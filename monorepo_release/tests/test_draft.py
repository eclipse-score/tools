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

"""End-to-end tests of `monorepo-release draft`.

Git runs for real against a local remote. Only the GitHub CLI is replaced.
"""

import subprocess
from pathlib import Path
from urllib.parse import quote

import pytest

from monorepo_release.src import github, reporting
from monorepo_release.src.cli import main
from monorepo_release.src.git import git
from monorepo_release.tests.gitrepo import REPOSITORY_URL, clone, commit

DRAFT_URL = f"{REPOSITORY_URL}/releases/tag/bazel%2Fv1.3.0"
DOCS_DRAFT = ("docs/v1.3.0", f"{REPOSITORY_URL}/releases/tag/docs%2Fv1.3.0")


class FakeGitHub:
    """Replaces the GitHub CLI with an in-memory list of releases.

    Attributes:
        drafts: ``(tag, url)`` of every draft release.
        created: Arguments and notes of every ``gh release create`` call.
        repo_views: Arguments of every ``gh repo view`` call.
        create_error: If set, ``gh release create`` fails with this message.
    """

    def __init__(self) -> None:
        self.drafts: list[tuple[str, str]] = [DOCS_DRAFT]
        self.created: list[tuple[tuple[str, ...], str | None]] = []
        self.repo_views: list[tuple[str, ...]] = []
        self.create_error: str | None = None

    def __call__(self, root: Path, *args: str, input_text: str | None = None) -> str:
        # gh must run in the checkout to select its default repository.
        assert root == Path.cwd()
        if args[:2] == ("repo", "view"):
            self.repo_views.append(args)
            return f"example/monorepo\tmain\t{REPOSITORY_URL}"
        elif args[0] == "api":
            assert "--paginate" in args
            return "\n".join(f"{tag}\t{url}" for tag, url in self.drafts)
        else:
            assert args[:2] == ("release", "create")
            self.created.append((args, input_text))
            if self.create_error:
                raise subprocess.CalledProcessError(1, args, stderr=self.create_error)
            tag = args[-1]
            url = f"{REPOSITORY_URL}/releases/tag/{quote(tag, safe='')}"
            self.drafts.append((tag, url))
            return url


@pytest.fixture
def fake_github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    """Install a ``FakeGitHub`` in place of the GitHub CLI."""
    fake = FakeGitHub()
    monkeypatch.setattr(github, "gh", fake)
    return fake


@pytest.fixture
def stale_checkout(
    github_remote: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Checkout without tags that is one feature commit behind the remote.

    The remote has the release ``bazel/v1.2.0`` and a pending feature.
    """
    git(github_remote, "tag", "bazel/v1.2.0")
    _ = commit(github_remote, "chore: prepare checkout", {"docs/index.md": "local"})
    checkout = clone(github_remote, tmp_path / "checkout", "--no-tags")
    _ = commit(
        github_remote,
        "feat: add setup flag (#27)",
        {".github/actions/_setup-bazel/action.yml": "new action"},
    )
    monkeypatch.chdir(checkout)
    return checkout


@pytest.mark.parametrize("shallow", [False, True], ids=["full", "shallow"])
def test_draft_dry_run_previews_remote_default_branch(
    github_remote: Path,
    tmp_path: Path,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    shallow: bool,
) -> None:
    # Given: a checkout without tags, behind the remote, maybe shallow
    git(github_remote, "tag", "bazel/v1.2.0")
    options = ["--no-tags", *(["--depth=1"] if shallow else [])]
    checkout = clone(github_remote, tmp_path / "checkout", *options)
    remote_head = commit(
        github_remote,
        "feat: add setup flag (#27)",
        {".github/actions/_setup-bazel/action.yml": "new action"},
    )
    monkeypatch.chdir(checkout)

    # When
    exit_code = main(["draft", "bazel", "--repo", "example/monorepo", "--dry-run"])

    # Then
    assert exit_code == 0
    assert capsys.readouterr().out == (
        f"Repository: {REPOSITORY_URL}\n"
        "Tag: bazel/v1.3.0\n"
        f"Target: main @ {remote_head}\n"
        "Comparison base: bazel/v1.2.0\n"
        "\n"
        f"- feat: add setup flag ([#27]({REPOSITORY_URL}/pull/27))\n"
    )
    assert fake_github.repo_views[-1][-2:] == ("--", "example/monorepo")
    assert not fake_github.created
    assert git(checkout, "tag", "--list").splitlines() == ["bazel/v1.2.0"]
    assert git(checkout, "rev-parse", "--is-shallow-repository") == "false"


def test_draft_accepts_shallow_fork_checkout(
    github_remote: Path,
    tmp_path: Path,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a shallow checkout of a fork commit that the target lacks
    git(github_remote, "tag", "bazel/v1.2.0")
    remote_head = commit(
        github_remote,
        "feat: add setup flag (#27)",
        {".github/actions/_setup-bazel/action.yml": "new action"},
    )
    fork = clone(github_remote, tmp_path / "fork")
    git(fork, "config", "user.name", "Fork tests")
    git(fork, "config", "user.email", "fork-tests@example.test")
    _ = commit(fork, "fix: fork-only change", {"docs/index.md": "fork"})
    checkout = clone(fork, tmp_path / "checkout", "--no-tags", "--depth=1")
    monkeypatch.chdir(checkout)

    # When
    exit_code = main(["draft", "bazel", "--repo", "example/monorepo", "--dry-run"])

    # Then: the target history is complete, although the checkout stays shallow
    assert exit_code == 0
    output = capsys.readouterr().out
    assert f"Target: main @ {remote_head}" in output.splitlines()
    assert "Tag: bazel/v1.3.0" in output.splitlines()
    assert git(checkout, "rev-parse", "--is-shallow-repository") == "true"


def test_draft_creates_release_at_remote_commit(
    github_remote: Path,
    stale_checkout: Path,
    fake_github: FakeGitHub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    local_head = git(stale_checkout, "rev-parse", "HEAD")
    remote_head = git(github_remote, "rev-parse", "HEAD")

    # When
    exit_code = main(["draft", "bazel"])

    # Then: the draft pins the remote commit, and the checkout is unchanged
    assert exit_code == 0
    assert capsys.readouterr().out == f"{DRAFT_URL}\n"
    assert fake_github.created == [
        (
            (
                "release",
                "create",
                "--repo",
                "github.com/example/monorepo",
                "--draft",
                "--target",
                remote_head,
                "--title",
                "bazel/v1.3.0",
                "--notes-file",
                "-",
                "--",
                "bazel/v1.3.0",
            ),
            f"- feat: add setup flag ([#27]({REPOSITORY_URL}/pull/27))\n",
        )
    ]
    assert git(stale_checkout, "rev-parse", "HEAD") == local_head
    assert git(stale_checkout, "rev-parse", "origin/main") == local_head
    assert not git(stale_checkout, "status", "--porcelain")


@pytest.mark.parametrize("tag", ["bazel/v1.3.0", "bazel/v1.3.0-rc.1"])
def test_draft_preserves_existing_draft(
    stale_checkout: Path,
    fake_github: FakeGitHub,
    capsys: pytest.CaptureFixture[str],
    tag: str,
) -> None:
    # Given: a draft for the module, possibly retagged by a maintainer, and a
    # draft of a nested module that must not count
    fake_github.drafts.append(("bazel/tools/v9.0.0", f"{REPOSITORY_URL}/nested"))
    fake_github.drafts.append((tag, DRAFT_URL))

    # When
    exit_code = main(["draft", "bazel"])

    # Then
    assert exit_code == 0
    assert capsys.readouterr().out == f"Existing draft for bazel: {DRAFT_URL}\n"
    assert not fake_github.created


def test_draft_reports_failed_creation(
    stale_checkout: Path,
    fake_github: FakeGitHub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    fake_github.create_error = "draft creation failed"

    # When
    exit_code = main(["draft", "bazel"])

    # Then
    assert exit_code == 1
    assert capsys.readouterr().err == "monorepo-release: draft creation failed\n"


@pytest.mark.parametrize(
    ("dry_run", "expected"),
    [
        (False, "No changes to draft for bazel.\n"),
        (True, "No changes to draft for bazel.\nComparison base: v51.0.0\n"),
    ],
    ids=["create", "dry-run"],
)
def test_draft_reports_no_changes_since_repository_tag(
    github_remote: Path,
    tmp_path: Path,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    dry_run: bool,
    expected: str,
) -> None:
    # Given: a repository release after the last module change
    checkout = clone(github_remote, tmp_path / "checkout")
    _ = commit(
        github_remote,
        "fix: update released workflow",
        {".github/workflows/bazel.yml": "released"},
    )
    git(github_remote, "tag", "v51.0.0")
    _ = commit(github_remote, "feat: update docs", {"docs/index.md": "updated"})
    monkeypatch.chdir(checkout)

    # When
    exit_code = main(["draft", "bazel", *(["--dry-run"] if dry_run else [])])

    # Then
    assert exit_code == 0
    assert capsys.readouterr().out == expected
    assert not fake_github.created


def test_draft_compares_with_local_repository_tag(
    github_remote: Path,
    tmp_path: Path,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a pending change that a local-only repository tag covers
    remote_head = commit(
        github_remote, "feat!: add setup flag", {".github/workflows/bazel.yml": "new"}
    )
    checkout = clone(github_remote, tmp_path / "checkout")
    git(checkout, "tag", "v99.0.0", remote_head)
    monkeypatch.chdir(checkout)

    # When
    exit_code = main(["draft", "bazel", "--dry-run"])

    # Then
    assert exit_code == 0
    assert capsys.readouterr().out == (
        "No changes to draft for bazel.\nComparison base: v99.0.0\n"
    )


def test_draft_aborts_on_conflicting_local_tag(
    github_remote: Path,
    tmp_path: Path,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a local tag with the name of a different remote tag
    checkout = clone(github_remote, tmp_path / "checkout")
    git(checkout, "tag", "v0.0.5")
    original_tag = git(checkout, "rev-parse", "v0.0.5")
    _ = commit(
        github_remote, "fix: update the workflow", {".github/workflows/bazel.yml": "x"}
    )
    git(github_remote, "tag", "v0.0.5")
    monkeypatch.chdir(checkout)

    # When
    exit_code = main(["draft", "bazel"])

    # Then: the local tag is kept, and no draft is created
    assert exit_code == 1
    assert "would clobber existing tag" in capsys.readouterr().err
    assert git(checkout, "rev-parse", "v0.0.5") == original_tag
    assert not fake_github.created


@pytest.mark.parametrize(
    ("previous_tag", "subject", "body", "expected"),
    [
        (None, "feat!: introduce workflows", "", "Tag: bazel/v0.0.1"),
        ("v51.0.0", "feat!: introduce workflows", "", "Tag: bazel/v0.0.1"),
        ("bazel/v1.2.3", "chore(deps)!: remove support", "", "Tag: bazel/v2.0.0"),
        (
            "bazel/v1.2.3",
            "feat: drop option",
            "Details.\n\nBREAKING CHANGE: --x is gone",
            "Tag: bazel/v2.0.0",
        ),
        (
            "bazel/v1.2.3",
            "chore(deps): update dependencies",
            "BREAKING-CHANGE: needs Bazel 8",
            "Tag: bazel/v2.0.0",
        ),
        (
            "bazel/v1.2.3",
            "feat: add support",
            "Mentions a BREAKING CHANGE: inline, not as a footer",
            "Tag: bazel/v1.3.0",
        ),
        ("bazel/v1.2.3", "Adjust workflow triggers", "", "Tag: bazel/v1.2.4"),
        (
            "bazel/v1.2.3",
            "chore(deps): update dependencies",
            "",
            "No changes to draft for bazel.",
        ),
    ],
)
def test_draft_derives_version_from_commit_messages(
    github_remote: Path,
    tmp_path: Path,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    previous_tag: str | None,
    subject: str,
    body: str,
    expected: str,
) -> None:
    # Given: one module change after the previous release, if any
    if previous_tag:
        git(github_remote, "tag", previous_tag)
    _ = commit(
        github_remote, subject, {".github/workflows/bazel.yml": "change"}, body=body
    )
    checkout = clone(github_remote, tmp_path / "checkout")
    monkeypatch.chdir(checkout)

    # When
    exit_code = main(["draft", "bazel", "--dry-run"])

    # Then
    assert exit_code == 0
    assert expected in capsys.readouterr().out.splitlines()


def test_draft_notes_escape_markdown(
    github_remote: Path,
    tmp_path: Path,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: subjects that Markdown would render as a nested list, a code
    # block, a heading, or a mention
    git(github_remote, "tag", "bazel/v1.2.0")
    for index, subject in enumerate(["   - indented", "# heading", "1. ping @user"]):
        _ = commit(github_remote, subject, {".github/workflows/bazel.yml": str(index)})
    checkout = clone(github_remote, tmp_path / "checkout")
    monkeypatch.chdir(checkout)

    # When
    exit_code = main(["draft", "bazel", "--dry-run"])

    # Then
    assert exit_code == 0
    assert capsys.readouterr().out.endswith(
        "\n- 1\\. ping @\u200buser\n- \\# heading\n- \\- indented\n"
    )


def test_draft_notes_omit_commits_beyond_size_limit(
    github_remote: Path,
    tmp_path: Path,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: more module changes than fit into the release notes
    git(github_remote, "tag", "bazel/v1.2.0")
    for index in range(3):
        _ = commit(
            github_remote,
            f"fix: change {index}",
            {".github/workflows/bazel.yml": str(index)},
        )
    checkout = clone(github_remote, tmp_path / "checkout")
    monkeypatch.chdir(checkout)
    monkeypatch.setattr(reporting, "NOTES_LIMIT_CHARS", 40)

    # When
    exit_code = main(["draft", "bazel", "--dry-run"])

    # Then: only complete items that fit are listed
    assert exit_code == 0
    assert capsys.readouterr().out.endswith(
        "\n- fix: change 2\n- fix: change 1\n\n"
        "Further commits are omitted because of GitHub's size limit.\n"
    )
