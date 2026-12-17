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
"""Reads which C/C++ files the traced build compiled.

Bazel can write a log of its build, the "build events", with one JSON object per
line (`--build_event_json_file`). With `--build_event_publish_all_actions`, the
log has an entry for every command that Bazel ran: its type, its target, the
command line and whether it worked.

Why not `bazel aquery`? It lists the commands that Bazel could run, not those
that it did run. Why not Bazel's execution log? It also lists all input files of
every command, so it grows beyond 1 GB for a QNX build.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Bazel's mnemonic of C/C++ compile actions, also of header parsing and of
# preprocessed assembler.
COMPILE_MNEMONIC = "CppCompile"


@dataclass(frozen=True)
class CompileAction:
    """A `CppCompile` action that the traced build executed.

    `source` is the argument of `-c`, relative to the execution root.
    """

    label: str
    source: str
    succeeded: bool


def compile_action(event: dict[str, Any]) -> CompileAction | None:
    """The compile action of one build event; `None` for other events.

    The supported toolchains pass the source right after `-c`.
    """
    action = event.get("action", {})
    command: list[str] = action.get("commandLine", [])
    if action.get("type") == COMPILE_MNEMONIC and "-c" in command[:-1]:
        compiled = CompileAction(
            label=action.get("label", ""),
            source=command[command.index("-c") + 1],
            succeeded=bool(action.get("success")),
        )
    else:
        compiled = None
    return compiled


def read_events(build_events: Path) -> Iterator[dict[str, Any]]:
    """The events of a JSON build event file, one at a time: the file can be large."""
    with build_events.open(encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


def tool_configurations(build_events: Path) -> set[str]:
    """Ids of the configurations in which Bazel builds tools for the build itself.

    `isTool` marks them; Bazel leaves it out for the configurations of the
    product.
    """
    return {
        event["id"]["configuration"]["id"]
        for event in read_events(build_events)
        if event.get("configuration", {}).get("isTool")
    }


def compile_actions(build_events: Path) -> list[CompileAction]:
    """The compile actions in a JSON build event file, in the order they finished.

    Build tools, e.g. a code generator, are left out. They are not part of the
    product, and CodeQL cannot see them: it is switched on by environment
    variables (`--action_env`), which Bazel does not pass to build tools.
    """
    tools = tool_configurations(build_events)
    actions = (
        compile_action(event)
        for event in read_events(build_events)
        if event["id"].get("actionCompleted", {}).get("configuration", {}).get("id")
        not in tools
    )
    return [action for action in actions if action is not None]
