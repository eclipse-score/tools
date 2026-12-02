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

"""Shared fixtures: isolated Git configuration and a sample monorepo."""

import os
from pathlib import Path

import pytest

from monorepo_release.src.git import git
from monorepo_release.tests.gitrepo import LABELER, REPOSITORY_URL, commit


@pytest.fixture(autouse=True)
def isolate_git_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's Git configuration and locale out of the tests."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)
    monkeypatch.delenv("GIT_CONFIG_PARAMETERS", raising=False)
    monkeypatch.setenv("LC_ALL", "C")


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """Monorepo with the modules `bazel` and `docs` and one initial commit."""
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "config", "user.name", "Release tests")
    git(root, "config", "user.email", "release-tests@example.test")
    _ = commit(
        root,
        "feat: add workflows",
        {
            ".github/labeler.yml": LABELER,
            ".github/workflows/bazel.yml": "workflow",
            ".github/actions/_setup-bazel/action.yml": "action",
            "docs/index.md": "docs",
        },
    )
    return root


@pytest.fixture
def github_remote(repository: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Serve ``repository`` as the Git remote behind ``REPOSITORY_URL``."""
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{repository.as_uri()}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", f"{REPOSITORY_URL}.git")
    return repository
