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
"""Normalization of the SARIF written by CodeQL.

CodeQL writes rules, artifacts, results and paths in an order that follows IDs
in the database, and these IDs vary between runs with the parallel extraction
and TRAP import. The normalization gives them one canonical order. The lines
of a message that merges several alerts keep CodeQL's order: the text does not
show where one alert ends.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, order=True)
class LocationKey:
    """Sort key of a SARIF location: file, start and end of its region, and its message."""

    uri: str
    start_line: int
    start_column: int
    end_line: int
    end_column: int
    message: str

    @classmethod
    def of(cls, location: dict[str, Any]) -> LocationKey:
        """The sort key of `location`."""
        physical = location.get("physicalLocation", {})
        region = physical.get("region", {})
        return cls(
            uri=physical.get("artifactLocation", {}).get("uri", ""),
            start_line=region.get("startLine", 0),
            start_column=region.get("startColumn", 0),
            end_line=region.get("endLine", 0),
            end_column=region.get("endColumn", 0),
            message=location.get("message", {}).get("text", ""),
        )


@dataclass(frozen=True, order=True)
class ResultKey:
    """Sort key of a normalized SARIF result.

    Rule, primary location and message; the whole result breaks ties.
    """

    rule: str
    location: LocationKey
    message: str
    result: str

    @classmethod
    def of(cls, result: dict[str, Any]) -> ResultKey:
        """The sort key of `result`."""
        locations = result.get("locations") or [{}]
        return cls(
            rule=result.get("ruleId", ""),
            location=LocationKey.of(locations[0]),
            message=result.get("message", {}).get("text", ""),
            result=canonical_json(result),
        )


def normalize_sarif(sarif: Path) -> None:
    """Put a SARIF file into canonical order, in place."""
    document = json.loads(sarif.read_text(encoding="utf-8"))
    for run in document.get("runs", []):
        normalize_sarif_run(run)
    normalized = sarif.with_name(sarif.name + ".normalized")
    normalized.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    os.replace(normalized, sarif)


def normalize_sarif_run(run: dict[str, Any]) -> None:
    """Put one SARIF run into canonical order: rules, artifacts, results and paths."""
    sort_rules_and_artifacts(run)
    for result in run.get("results", []):
        # The paths of a path-problem result, each with its steps in order.
        result.get("codeFlows", []).sort(key=canonical_json)
    run.get("results", []).sort(key=ResultKey.of)
    run.get("properties", {}).get("metricResults", []).sort(key=canonical_json)


def canonical_json(value: object) -> str:
    """`value` as JSON with sorted keys, a stable sort key for any SARIF object."""
    return json.dumps(value, sort_keys=True)


def sort_rules_and_artifacts(run: dict[str, Any]) -> None:
    """Sort the rules and artifacts of one SARIF run and remap their indices."""
    driver = run.get("tool", {}).get("driver", {})
    rules = sorted(
        enumerate(driver.get("rules", [])), key=lambda item: item[1].get("id", "")
    )
    rule_index = {old: new for new, (old, _) in enumerate(rules)}
    driver["rules"] = [rule for _, rule in rules]

    artifacts = sorted(
        enumerate(run.get("artifacts", [])),
        key=lambda item: item[1].get("location", {}).get("uri", ""),
    )
    artifact_index = {old: new for new, (old, _) in enumerate(artifacts)}
    if "artifacts" in run:
        run["artifacts"] = [artifact for _, artifact in artifacts]
    for artifact in run.get("artifacts", []):
        # Artifacts refer to themselves and their parent by index, too.
        location = artifact.get("location", {})
        if "index" in location:
            location["index"] = artifact_index[location["index"]]
        if "parentIndex" in artifact:
            artifact["parentIndex"] = artifact_index[artifact["parentIndex"]]

    # Some queries report a number, not findings, e.g. the lines of code in
    # `cpp-queries`. CodeQL writes these numbers to a separate list, which also
    # refers to the rules by index.
    metric_results = run.get("properties", {}).get("metricResults", [])
    for result in [*run.get("results", []), *metric_results]:
        if "ruleIndex" in result:
            result["ruleIndex"] = rule_index[result["ruleIndex"]]
        if "index" in result.get("rule", {}):
            result["rule"]["index"] = rule_index[result["rule"]["index"]]
    for key, value in run.items():
        if key != "artifacts":
            remap_artifact_indices(value, artifact_index)


def remap_artifact_indices(value: object, artifact_index: dict[int, int]) -> None:
    """Remap the artifact locations below `value` to the new artifact indices.

    Locations that also carry a URI drop the index instead.
    """
    if isinstance(value, dict):
        location = value.get("artifactLocation")
        if isinstance(location, dict) and "index" in location:
            if location.get("uri"):
                del location["index"]
            else:
                location["index"] = artifact_index[location["index"]]
        for child in value.values():
            remap_artifact_indices(child, artifact_index)
    elif isinstance(value, list):
        for child in value:
            remap_artifact_indices(child, artifact_index)
