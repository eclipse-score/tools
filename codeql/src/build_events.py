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
"""C/C++ compile actions of the traced build, from its build events.

The traced build writes its Build Event Protocol stream as JSON lines
(`--build_event_json_file`), with an `ActionExecuted` event for every action
it executed (`--build_event_publish_all_actions`): its mnemonic, label,
success and command line. Unlike `bazel aquery`, this is what actually ran:
no action of a target that failed or was skipped, and exactly the configured
targets and configurations of the build. Unlike an execution log, it holds no
input lists, which make a JSON execution log of a QNX build grow beyond 1 GB.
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

    `source` is the argument of `-c`, relative to the execution root, or
    `None` when it may be hidden in a compiler parameter file.
    """

    label: str
    source: str | None
    succeeded: bool


def compile_action(event: dict[str, Any]) -> CompileAction | None:
    """The compile action of one build event; `None` for other events.

    An action without `-c` is left out unless it uses a parameter file, which
    may contain the source argument and must not be silently ignored.
    """
    action = event.get("action", {})
    command: list[str] = action.get("commandLine", [])
    if action.get("type") == COMPILE_MNEMONIC and "-c" in command[:-1]:
        source = command[command.index("-c") + 1]
        compiled = CompileAction(
            label=action.get("label", ""),
            source=None if source.startswith("@") else source,
            succeeded=bool(action.get("success")),
        )
    elif action.get("type") == COMPILE_MNEMONIC and any(
        arg.startswith("@") for arg in command
    ):
        compiled = CompileAction(
            label=action.get("label", ""),
            source=None,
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

    Those of build tools, e.g. a code generator, are left out: they are not part
    of the product, and CodeQL does not see them, because Bazel does not pass
    `--action_env`, and with it the tracer, to them.
    """
    tools = tool_configurations(build_events)
    actions = (
        compile_action(event)
        for event in read_events(build_events)
        if event["id"].get("actionCompleted", {}).get("configuration", {}).get("id")
        not in tools
    )
    return [action for action in actions if action is not None]
