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

import json
from pathlib import Path
from typing import Any

from codeql.src.sarif import (
    normalize_merged_message,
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


def location(uri: str, line: int) -> dict[str, Any]:
    """A SARIF location in `uri` at `line`."""
    return {
        "physicalLocation": {
            "artifactLocation": {"uri": uri},
            "region": {"startLine": line},
        }
    }


def merged_result(first: str, second: str) -> dict[str, Any]:
    """A merged result whose message lines link to `first` and `second`, in this order."""
    return {
        "ruleId": "r",
        "locations": [location("a.cpp", 1)],
        "message": {"text": "Uses [x](1).\nUses [x](2)."},
        "relatedLocations": [
            {"id": 1, **location(first, 5)},
            {"id": 2, **location(second, 5)},
        ],
    }


def test_merged_messages_do_not_depend_on_the_database_order(tmp_path: Path):
    # Given the same two merged alerts and another result, once per database order
    other = {
        "ruleId": "q",
        "locations": [location("b.cpp", 3)],
        "message": {"text": "Q"},
    }
    sarifs = []
    for name, results in [
        ("one", [merged_result("x.h", "y.h"), other]),
        ("two", [other, merged_result("y.h", "x.h")]),
    ]:
        sarif = tmp_path / f"{name}.sarif"
        sarif.write_text(json.dumps({"runs": [{"results": results}]}))
        sarifs.append(sarif)

    # When both are normalized
    for sarif in sarifs:
        normalize_sarif(sarif)

    # Then the files are identical
    assert sarifs[0].read_text() == sarifs[1].read_text()
    # And results, message lines and related locations are in canonical order
    [run] = json.loads(sarifs[0].read_text())["runs"]
    assert [result["ruleId"] for result in run["results"]] == ["q", "r"]
    merged = run["results"][1]
    assert merged["message"]["text"] == "Uses [x](1).\nUses [x](2)."
    assert [
        (related["id"], related["physicalLocation"]["artifactLocation"]["uri"])
        for related in merged["relatedLocations"]
    ] == [(1, "x.h"), (2, "y.h")]


def test_unlinked_related_locations_follow_the_linked_ones_with_their_own_ids():
    # Given a result whose message links only to its second related location
    result: dict[str, Any] = {
        "ruleId": "r",
        "message": {"text": "Uses [x](2)."},
        "relatedLocations": [
            {"id": 1, **location("z.h", 1)},
            {"id": 2, **location("y.h", 1)},
            location("a.h", 1),
        ],
    }

    # When it is normalized
    normalize_merged_message(result)

    # Then the linked location comes first as ID 1, the others follow sorted
    assert result["message"]["text"] == "Uses [x](1)."
    assert [
        (related.get("id"), related["physicalLocation"]["artifactLocation"]["uri"])
        for related in result["relatedLocations"]
    ] == [(1, "y.h"), (None, "a.h"), (2, "z.h")]
