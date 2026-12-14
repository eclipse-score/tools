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

CodeQL writes rules, artifacts, results and the lines of merged messages in an
order that follows IDs in the database, and these IDs vary between runs with
the parallel extraction and TRAP import. The normalization gives one canonical
order, so that runs on the same code differ only where their databases do.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

# A link to a related location in a message, `[text](id)`.
LINK = re.compile(r"\[((?:[^\]\\]|\\.)*)\]\((\d+)\)")

# Sort key of a location: URI, start and end of its region, and its message.
LocationKey = tuple[str, int, int, int, int, str]


def normalize_sarif(sarif: Path) -> None:
    """Put a SARIF file into canonical order, in place."""
    document = json.loads(sarif.read_text(encoding="utf-8"))
    for run in document.get("runs", []):
        normalize_sarif_run(run)
        for result in run.get("results", []):
            normalize_merged_message(result)
        run.get("results", []).sort(key=result_key)
    normalized = sarif.with_name(sarif.name + ".normalized")
    normalized.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    os.replace(normalized, sarif)


def normalize_sarif_run(run: dict[str, Any]) -> None:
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

    for result in run.get("results", []):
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


def location_key(location: dict[str, Any]) -> LocationKey:
    """Sort key of a SARIF location."""
    physical = location.get("physicalLocation", {})
    region = physical.get("region", {})
    return (
        physical.get("artifactLocation", {}).get("uri", ""),
        region.get("startLine", 0),
        region.get("startColumn", 0),
        region.get("endLine", 0),
        region.get("endColumn", 0),
        location.get("message", {}).get("text", ""),
    )


def normalize_merged_message(result: dict[str, Any]) -> None:
    """Sort the lines of a merged message in place and renumber its links.

    CodeQL merges the alerts of one rule at one location into one result with
    a message line per alert, in database order. The lines are sorted by their
    text and the locations they link to; links and related locations are then
    numbered in order of appearance. Related locations that no line links to
    follow, sorted and numbered on, so that no ID is used twice.
    """
    related = {
        location["id"]: location
        for location in result.get("relatedLocations", [])
        if "id" in location
    }

    def line_key(line: str) -> tuple[str, list[LocationKey]]:
        """Sort key of a message line: its text without link targets, then the locations it links to."""
        targets = [int(match.group(2)) for match in LINK.finditer(line)]
        return (
            LINK.sub(lambda match: f"[{match.group(1)}]", line),
            [location_key(related[target]) for target in targets if target in related],
        )

    new_ids: dict[int, int] = {}
    renumbered: list[dict[str, Any]] = []

    def renumber(match: re.Match[str]) -> str:
        """The link with its new ID, in order of appearance."""
        old = int(match.group(2))
        if old not in related:
            replacement = match.group(0)
        else:
            if old not in new_ids:
                new_ids[old] = len(new_ids) + 1
                renumbered.append({**related[old], "id": new_ids[old]})
            replacement = f"[{match.group(1)}]({new_ids[old]})"
        return replacement

    message = result.get("message", {})
    if "text" in message:
        lines = sorted(message["text"].split("\n"), key=line_key)
        message["text"] = "\n".join(LINK.sub(renumber, line) for line in lines)
    if "relatedLocations" in result:
        unlinked = sorted(
            (
                location
                for location in result["relatedLocations"]
                if location.get("id") not in new_ids
            ),
            key=location_key,
        )
        next_id = len(new_ids) + 1
        for location in unlinked:
            if "id" in location:
                location["id"] = next_id
                next_id += 1
            renumbered.append(location)
        result["relatedLocations"] = renumbered


def result_key(result: dict[str, Any]) -> tuple[str, LocationKey, str, str]:
    """Sort key of a normalized SARIF result: rule, primary location, message, and the whole result as a tie breaker."""
    locations = result.get("locations") or [{}]
    return (
        result.get("ruleId", ""),
        location_key(locations[0]),
        result.get("message", {}).get("text", ""),
        json.dumps(result, sort_keys=True),
    )
