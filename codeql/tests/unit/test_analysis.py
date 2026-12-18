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
    PackSuite,
    SuiteError,
    coding_standards_root,
    query_suite,
    resolve_suite,
)
from codeql.src.options import QuerySuite


def write_pack(root: Path, name: str, *suites: str) -> Path:
    """Write a pack with `suites` and return its qlpack.yml."""
    (root / "codeql-suites").mkdir(parents=True)
    for suite in suites:
        (root / "codeql-suites" / f"{suite}.qls").write_text("")
    qlpack = root / "qlpack.yml"
    qlpack.write_text(f"name: codeql/{name}-coding-standards\nversion: '2.63.0'\n")
    return qlpack


def test_a_suite_is_found_in_its_pack(tmp_path: Path):
    # Given a pack with two suites
    qlpack = write_pack(
        tmp_path / "misra", "misra-cpp", "misra-cpp-default", "misra-cpp-required"
    )

    # When a suite of it is resolved
    suite = resolve_suite(
        {"misra-cpp": qlpack}, QuerySuite("misra-cpp", "misra-cpp-required")
    )

    # Then it is named by the pack's name, version and suite path
    assert suite.spec == (
        "codeql/misra-cpp-coding-standards@2.63.0:codeql-suites/misra-cpp-required.qls"
    )
    assert suite.root == tmp_path / "misra"


def test_an_unknown_suite_lists_the_suites_of_its_pack(tmp_path: Path):
    # Given a pack with two suites
    qlpack = write_pack(
        tmp_path / "cert", "cert-cpp", "cert-cpp-l1", "cert-cpp-default"
    )

    # When / Then a wrong suite name fails, and the error lists the valid names
    with pytest.raises(RuntimeError, match="are: cert-cpp-default, cert-cpp-l1"):
        resolve_suite({"cert-cpp": qlpack}, QuerySuite("cert-cpp", "cert-cpp-l4"))
    # And a pack that is not available fails, and the error names that pack
    with pytest.raises(RuntimeError, match="pack 'autosar-cpp' is not available"):
        resolve_suite(
            {"cert-cpp": qlpack}, QuerySuite("autosar-cpp", "autosar-default")
        )


@pytest.mark.parametrize("name", ["cpp-lgtm", "cpp-lgtm-full"])
def test_the_lgtm_suites_are_rejected(tmp_path: Path, name: str):
    """These suites let source comments suppress findings without a deviation record."""
    # Given the pack of CodeQL's own queries, which has the suite
    qlpack = write_pack(tmp_path / "cpp-queries", "cpp-queries", name)

    # When / Then the suite is rejected, and the error names an alternative
    with pytest.raises(SuiteError, match="cpp-security-and-quality"):
        resolve_suite({"cpp-queries": qlpack}, QuerySuite("cpp-queries", name))


def test_coding_standards_root_is_four_levels_above_the_common_pack(tmp_path: Path):
    # Given the common pack of the coding-standards sources
    common = tmp_path / "cpp" / "common" / "src"
    common.mkdir(parents=True)
    (common / "qlpack.yml").write_text("")

    # When / Then the sources root is four levels up
    assert coding_standards_root(common / "qlpack.yml") == tmp_path


SUITES = [
    PackSuite(Path("/m"), "codeql/misra-cpp-coding-standards", "2.63.0", "m.qls"),
    PackSuite(Path("/c"), "codeql/cert-cpp-coding-standards", "2.63.0", "c.qls"),
]


def test_query_filters_of_the_config_apply_to_all_suites(tmp_path: Path):
    # Given a code scanning config with query filters
    config = tmp_path / "config.yaml"
    config.write_text("query-filters:\n  - exclude:\n      tags contain: slow\n")

    # When the suites of two packs are combined
    suite = query_suite(SUITES, config, tmp_path / "x.qls")

    # Then the suite imports both and applies the filters after them
    assert suite is not None
    assert yaml.safe_load(suite.read_text()) == [
        {
            "import": "m.qls",
            "from": "codeql/misra-cpp-coding-standards",
            "version": "2.63.0",
        },
        {
            "import": "c.qls",
            "from": "codeql/cert-cpp-coding-standards",
            "version": "2.63.0",
        },
        {"exclude": {"tags contain": "slow"}},
    ]


def test_without_query_filters_the_pack_suites_are_used_as_is(tmp_path: Path):
    # Given a code scanning config without query filters
    config = tmp_path / "config.yaml"
    config.write_text("paths-ignore: [gen]\n")

    # When / Then no combined suite is written
    assert query_suite(SUITES, config, tmp_path / "y.qls") is None
