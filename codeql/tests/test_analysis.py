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
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from codeql.src.analysis import (
    coding_standards_root,
    pack_root,
    query_suite,
    read_pack_identity,
)


def test_pack_identity_and_missing_suite(tmp_path: Path):
    # Given a pack with one suite
    (tmp_path / "qlpack.yml").write_text(
        "name: codeql/misra-cpp-coding-standards\nversion: '2.63.0'\n"
    )
    (tmp_path / "codeql-suites").mkdir()
    (tmp_path / "codeql-suites" / "misra-cpp-default.qls").write_text("")

    # When its root and identity are read
    root = pack_root(tmp_path / "qlpack.yml", "codeql-suites/misra-cpp-default.qls")

    # Then name and version come from qlpack.yml
    assert read_pack_identity(root) == ("codeql/misra-cpp-coding-standards", "2.63.0")
    # And a suite the pack does not have is an error
    with pytest.raises(RuntimeError, match="missing"):
        pack_root(tmp_path / "qlpack.yml", "codeql-suites/other.qls")


def test_coding_standards_root_is_four_levels_above_the_common_pack(tmp_path: Path):
    # Given the common pack of the coding-standards sources
    common = tmp_path / "cpp" / "common" / "src"
    common.mkdir(parents=True)
    (common / "qlpack.yml").write_text("")

    # When / Then the sources root is four levels up
    assert coding_standards_root(common / "qlpack.yml") == tmp_path


def test_query_filters_of_the_config_wrap_the_pack_suite(tmp_path: Path):
    # Given a code scanning config with query filters
    config = tmp_path / "config.yaml"
    config.write_text("query-filters:\n  - exclude:\n      tags contain: slow\n")

    # When the suite is built
    suite = query_suite(
        "codeql/misra-cpp-coding-standards",
        "2.63.0",
        "s.qls",
        config,
        tmp_path / "x.qls",
    )

    # Then it imports the pack suite and applies the filters
    assert suite is not None
    assert yaml.safe_load(suite.read_text()) == [
        {
            "import": "s.qls",
            "from": "codeql/misra-cpp-coding-standards",
            "version": "2.63.0",
        },
        {"exclude": {"tags contain": "slow"}},
    ]


def test_without_query_filters_the_pack_suite_is_used_as_is(tmp_path: Path):
    # Given a code scanning config without query filters
    config = tmp_path / "config.yaml"
    config.write_text("paths-ignore: [gen]\n")

    # When / Then no wrapping suite is written
    assert query_suite("p", "1", "s.qls", config, tmp_path / "y.qls") is None
