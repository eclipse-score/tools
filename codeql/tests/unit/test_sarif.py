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

from copy import deepcopy
from pathlib import Path
from typing import Any

from codeql.src.sarif import (
    normalize_sarif,
    normalize_sarif_run,
)


def test_sarif_is_normalized_in_place_without_leftovers(tmp_path: Path):
    # Given a SARIF file with unsorted rules
    sarif = tmp_path / "codeql.sarif"
    sarif.write_text(
        '{"runs": [{"tool": {"driver": {"rules": [{"id": "b"}, {"id": "a"}]}}}]}'
    )

    # When it is normalized
    normalize_sarif(sarif)

    # Then the file is rewritten in place with sorted rules
    assert [p.name for p in tmp_path.iterdir()] == ["codeql.sarif"]
    assert '"id": "a"' in sarif.read_text().split('"id": "b"')[0]


def test_sarif_rules_and_artifacts_are_sorted_with_indices_remapped():
    # Given a run whose results and artifacts refer to rules and artifacts by index
    run: dict[str, Any] = {
        "tool": {"driver": {"rules": [{"id": "b"}, {"id": "a"}]}},
        "artifacts": [
            {"location": {"uri": "z.cpp", "index": 0}},
            {"location": {"uri": "a.cpp", "index": 1}, "parentIndex": 0},
        ],
        "results": [
            {
                "ruleIndex": 0,
                "rule": {"id": "b", "index": 0},
                "locations": [{"physicalLocation": {"artifactLocation": {"index": 0}}}],
            },
            {
                "ruleIndex": 1,
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": "a.cpp", "index": 1}
                        }
                    }
                ],
            },
        ],
    }

    # When it is normalized
    normalize_sarif_run(run)

    # Then rules and artifacts are sorted and every index follows them
    assert [rule["id"] for rule in run["tool"]["driver"]["rules"]] == ["a", "b"]
    assert [artifact["location"] for artifact in run["artifacts"]] == [
        {"uri": "a.cpp", "index": 0},
        {"uri": "z.cpp", "index": 1},
    ]
    assert run["artifacts"][0]["parentIndex"] == 1
    first, second = run["results"]
    assert first["ruleIndex"] == 1 and first["rule"]["index"] == 1
    assert first["locations"][0]["physicalLocation"]["artifactLocation"] == {"index": 1}
    assert second["ruleIndex"] == 0
    assert second["locations"][0]["physicalLocation"]["artifactLocation"] == {
        "uri": "a.cpp"
    }


def location(file: str, line: int = 1) -> dict[str, Any]:
    """A SARIF location in `file` at `line`."""
    return {
        "physicalLocation": {
            "artifactLocation": {"uri": file},
            "region": {"startLine": line},
        }
    }


def finding(rule: str, file: str, line: int, message: str = "") -> dict[str, Any]:
    """A SARIF result of `rule` in `file` at `line`."""
    return {
        "ruleId": rule,
        "locations": [location(file, line)],
        "message": {"text": message},
    }


def test_results_are_sorted_by_rule_then_location_then_message():
    # Given results in the order of the database
    run: dict[str, Any] = {
        "results": [
            finding("cpp/misra/rule-b", "a.cpp", 1),
            finding("cpp/misra/rule-a", "b.cpp", 7),
            finding("cpp/misra/rule-a", "b.cpp", 3, "second"),
            finding("cpp/misra/rule-a", "b.cpp", 3, "first"),
        ]
    }

    # When the run is normalized
    normalize_sarif_run(run)

    # Then they are sorted by rule, then file and line, then message
    assert run["results"] == [
        finding("cpp/misra/rule-a", "b.cpp", 3, "first"),
        finding("cpp/misra/rule-a", "b.cpp", 3, "second"),
        finding("cpp/misra/rule-a", "b.cpp", 7),
        finding("cpp/misra/rule-b", "a.cpp", 1),
    ]


def test_normalization_preserves_multiline_messages_and_related_location_ids():
    # Each line can contain links without representing a separate alert.
    result = finding("cpp/rule", "a.cpp", 1, "From [source](2)\nTo [sink](1)")
    result["relatedLocations"] = [
        {"id": 2, **location("source.h")},
        {"id": 1, **location("sink.h")},
    ]
    expected = deepcopy(result)
    normalize_sarif_run({"results": [result]})
    assert result == expected


def path(*files: str) -> dict[str, Any]:
    """A code flow through `files`, in this order."""
    return {
        "threadFlows": [{"locations": [{"location": location(file)} for file in files]}]
    }


def test_paths_of_a_result_are_sorted_but_not_their_steps():
    # Given a path-problem result with two paths in the order of the database
    result = finding("cpp/path-rule", "a.cpp", 1)
    result["codeFlows"] = [path("source.cpp", "b.cpp"), path("source.cpp", "a.cpp")]

    # When the run is normalized
    normalize_sarif_run({"results": [result]})

    # Then the paths are sorted, each with its steps in order
    assert result["codeFlows"] == [
        path("source.cpp", "a.cpp"),
        path("source.cpp", "b.cpp"),
    ]
