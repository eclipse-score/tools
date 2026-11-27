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

"""End-to-end tests of `monorepo-release status` against real Git repositories."""

from pathlib import Path

import pytest

from monorepo_release.src.cli import main
from monorepo_release.src.git import git
from monorepo_release.tests.gitrepo import (
    LABELER,
    REPOSITORY_URL,
    clone,
    commit,
    listed_subjects,
    table_rows,
)


@pytest.fixture
def step_summary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Emulate GitHub Actions and return the path of the step summary."""
    path = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/monorepo")
    return path


def test_status_compares_with_latest_reachable_module_tag(
    repository: Path,
    step_summary: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: module releases, a higher release on an unmerged branch, a
    # pre-release, a repository tag that a module tag overrides, and a Git
    # configuration that prints tag lists in columns
    git(repository, "config", "column.ui", "always")
    git(repository, "tag", "bazel/v0.9.0")
    git(repository, "tag", "bazel/v0.10.0")
    git(repository, "tag", "docs/v1.0.0")
    git(repository, "switch", "--quiet", "-c", "unrelated")
    _ = commit(
        repository, "feat: unrelated branch", {".github/workflows/bazel.yml": "side"}
    )
    git(repository, "tag", "bazel/v99.0.0")
    git(repository, "switch", "--quiet", "main")
    git(repository, "rm", "--quiet", ".github/actions/_setup-bazel/action.yml")
    removal = commit(repository, "fix: remove setup action (#12)")
    _ = commit(
        repository, "ci(bazel): housekeeping", {".github/workflows/bazel.yml": "ci"}
    )
    git(repository, "tag", "bazel/v100.0.0-rc.1")
    git(repository, "tag", "v51.0.0")
    # An uncommitted configuration change must not affect the report.
    _ = (repository / ".github/labeler.yml").write_text("{}", encoding="utf-8")
    monkeypatch.chdir(repository / "docs")

    # When
    exit_code = main(["status"])

    # Then
    output = capsys.readouterr().out
    assert exit_code == 0
    assert "bazel bazel/v0.10.0 bazel/v0.10.0 Changed" in table_rows(output)
    assert "docs docs/v1.0.0 docs/v1.0.0 Unchanged" in table_rows(output)
    assert listed_subjects(output, "bazel") == ["fix: remove setup action (#12)"]
    assert "Warning: uncommitted and untracked changes" in output
    assert (
        f"- [{removal[:7]}]({REPOSITORY_URL}/commit/{removal}) "
        f"fix: remove setup action ([#12]({REPOSITORY_URL}/pull/12))"
        in step_summary.read_text(encoding="utf-8")
    )


def test_status_compares_unreleased_modules_with_latest_repository_tag(
    repository: Path,
    step_summary: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: repository releases, an unmerged and a pre-release tag, and a
    # module added after the last repository release
    git(repository, "tag", "v0.9.0")
    _ = commit(
        repository,
        "fix: update released workflow",
        {".github/workflows/bazel.yml": "released"},
    )
    git(repository, "tag", "-a", "v0.10.0", "-m", "Repository release")
    git(repository, "switch", "--quiet", "-c", "other")
    _ = commit(
        repository, "fix: update other branch", {".github/workflows/bazel.yml": "other"}
    )
    git(repository, "tag", "v99.0.0")
    git(repository, "switch", "--quiet", "main")
    _ = commit(
        repository,
        "feat: add pending workflow option",
        {".github/workflows/bazel.yml": "pending"},
    )
    git(repository, "tag", "v100.0.0-rc.1")
    formatter = """\
formatter:
  - changed-files:
      - any-glob-to-any-file: "tools/formatter/**"
"""
    _ = commit(
        repository,
        "feat: add formatter",
        {
            ".github/labeler.yml": LABELER + formatter,
            "tools/formatter/main.py": "# formatter",
        },
    )
    monkeypatch.chdir(repository)

    # When
    exit_code = main(["status"])

    # Then
    output = capsys.readouterr().out
    assert exit_code == 0
    rows = table_rows(output)
    assert "bazel — v0.10.0 Changed" in rows
    assert "docs — v0.10.0 Unchanged" in rows
    assert "formatter — v0.10.0 New" in rows
    assert listed_subjects(output, "bazel") == ["feat: add pending workflow option"]
    summary = step_summary.read_text(encoding="utf-8")
    assert "| bazel | — | v0.10.0 | Changed |" in summary
    assert "| docs | — | v0.10.0 | Unchanged |" in summary
    assert "| formatter | — | v0.10.0 | New |" in summary


def test_status_fetches_full_history_from_shallow_checkout(
    repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a shallow clone that lacks the release tag's commit
    git(repository, "tag", "bazel/v1.2.0")
    head = commit(
        repository, "fix: adjust triggers", {".github/workflows/bazel.yml": "change"}
    )
    checkout = clone(repository, tmp_path / "checkout", "--depth=1")
    monkeypatch.chdir(checkout)

    # When
    exit_code = main(["status"])

    # Then
    assert exit_code == 0
    output = capsys.readouterr().out
    assert "bazel bazel/v1.2.0 bazel/v1.2.0 Changed" in table_rows(output)
    assert git(checkout, "rev-parse", "--is-shallow-repository") == "false"
    assert git(checkout, "rev-parse", "HEAD") == head


def test_status_fetches_missing_tags_from_the_tracking_remote(
    repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a clone without tags whose branch tracks `upstream`, plus an
    # unreachable `origin`, and newer tags and commits on the remote
    git(repository, "tag", "-a", "v0.0.5", "-m", "Repository release")
    checkout = clone(repository, tmp_path / "checkout", "--no-tags", "-o", "upstream")
    git(checkout, "remote", "add", "origin", str(tmp_path / "missing"))
    head = git(checkout, "rev-parse", "HEAD")
    git(repository, "tag", "docs/v1.0.0")
    remote_head = commit(
        repository, "fix: adjust triggers", {".github/workflows/bazel.yml": "change"}
    )
    monkeypatch.chdir(checkout)

    # When
    exit_code = main(["status"])

    # Then: the report covers the local HEAD with the remote tags
    assert exit_code == 0
    rows = table_rows(capsys.readouterr().out)
    assert "bazel — v0.0.5 Unchanged" in rows
    assert "docs docs/v1.0.0 docs/v1.0.0 Unchanged" in rows
    assert git(checkout, "rev-parse", "HEAD") == head
    assert git(checkout, "rev-parse", "upstream/main") == remote_head


def test_status_aborts_if_tags_cannot_be_fetched(
    repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a remote that does not exist
    git(repository, "remote", "add", "origin", str(tmp_path / "missing"))
    monkeypatch.chdir(repository)

    # When
    exit_code = main(["status"])

    # Then
    assert exit_code == 1
    output = capsys.readouterr()
    assert not output.out
    assert "does not appear to be a git repository" in output.err


def test_status_excludes_descendants_of_a_former_file(
    repository: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a module file replaced by a directory of the same name, which a
    # Git pathspec for the file would also match
    git(repository, "tag", "bazel/v1.2.0")
    workflow = ".github/workflows/bazel.yml"
    git(repository, "rm", "--quiet", "--", workflow)
    _ = commit(repository, "fix: remove workflow")
    _ = commit(repository, "feat: add unrelated file", {f"{workflow}/README": "docs"})
    monkeypatch.chdir(repository)

    # When
    exit_code = main(["status"])

    # Then
    assert exit_code == 0
    output = capsys.readouterr().out
    assert listed_subjects(output, "bazel") == ["fix: remove workflow"]


def test_status_globstar_matches_zero_or_more_directories(
    repository: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a `**` pattern and changes at several directory depths
    git(repository, "tag", "bazel/v1.2.0")
    labeler = """\
bazel.yml:
  - changed-files:
      - any-glob-to-any-file: "examples/**/sample-*.yml"
"""
    _ = commit(
        repository,
        "fix: update base sample",
        {".github/labeler.yml": labeler, "examples/sample-1.yml": "sample"},
    )
    _ = commit(
        repository,
        "fix: update nested sample",
        {"examples/.nested/one/sample-2.yml": "sample"},
    )
    _ = commit(
        repository,
        "feat: add sample directory",
        {"examples/sample-dir/a.yml": "unrelated"},
    )
    monkeypatch.chdir(repository)

    # When
    exit_code = main(["status"])

    # Then
    assert exit_code == 0
    output = capsys.readouterr().out
    assert listed_subjects(output, "bazel") == [
        "fix: update nested sample",
        "fix: update base sample",
    ]


def test_status_rejects_duplicate_labels(
    repository: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a configuration that defines `bazel` twice
    labeler = """\
bazel:
  - changed-files:
      - any-glob-to-any-file: "old/**"
bazel:
  - changed-files:
      - any-glob-to-any-file: "new/**"
"""
    _ = commit(repository, "chore: configure paths", {".github/labeler.yml": labeler})
    monkeypatch.chdir(repository)

    # When
    exit_code = main(["status"])

    # Then
    assert exit_code == 1
    assert "duplicate mapping key" in capsys.readouterr().err


def test_status_accepts_overridden_merge_keys(
    repository: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: a merged rule that overrides its own merge key and is reused by
    # an alias after the first merge resolved it
    git(repository, "tag", "v1.0.0")
    labeler = """\
bazel.yml:
  - changed-files:
      - <<: &workflow
          <<: {any-glob-to-any-file: "unused/**"}
          any-glob-to-any-file: .github/workflows/bazel.yml
docs:
  - changed-files:
      - *workflow
"""
    _ = commit(
        repository,
        "fix: share workflow paths",
        {".github/labeler.yml": labeler, ".github/workflows/bazel.yml": "shared"},
    )
    monkeypatch.chdir(repository)

    # When
    exit_code = main(["status"])

    # Then
    assert exit_code == 0
    output = capsys.readouterr().out
    assert listed_subjects(output, "bazel") == ["fix: share workflow paths"]
    assert listed_subjects(output, "docs") == ["fix: share workflow paths"]
