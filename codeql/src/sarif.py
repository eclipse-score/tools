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
"""Normalization of the SARIF written by CodeQL."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def normalize_sarif_rule_order(sarif: Path) -> None:
    """Sort rules and artifacts in place, so that reruns produce byte-identical SARIF."""
    document = json.loads(sarif.read_text(encoding="utf-8"))
    for run in document.get("runs", []):
        normalize_sarif_run(run)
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
