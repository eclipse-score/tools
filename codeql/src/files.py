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
"""Small helpers shared by the modules of the analysis."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import yaml


def real_path(path: str | Path) -> Path:
    """Absolute path with symlinks resolved.

    Bazel runfiles are a symlink farm, and CodeQL's pack and data-extension
    lookups do not follow symlinks.
    """
    return Path(os.path.realpath(os.path.abspath(path)))


def read_yaml(path: Path) -> dict[str, Any]:
    """Top-level mapping of a YAML file; empty if the file holds anything else."""
    data: object = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


@contextmanager
def isolated_codeql_environment(
    codeql: Path, directory: Path
) -> Iterator[dict[str, str]]:
    """Environment for CodeQL commands that read no user configuration.

    An empty `$HOME` in `directory`, removed afterwards, keeps the user's
    CodeQL configuration, such as `--rows`, out of the results and holds the
    compilation cache of a query compiled from source. The CodeQL CLI comes
    first on `PATH`, for scripts that call `codeql`.
    """
    env = dict(os.environ)
    env["PATH"] = f"{codeql.parent}{os.pathsep}{env.get('PATH', '')}"
    with tempfile.TemporaryDirectory(prefix="codeql_home_", dir=directory) as home:
        env["HOME"] = home
        yield env
