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

    An action without `-c` compiles no single source file and is left out.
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


def compile_actions(build_events: Path) -> list[CompileAction]:
    """The compile actions in a JSON build event file, in the order they finished."""
    with build_events.open(encoding="utf-8") as lines:
        actions = (compile_action(json.loads(line)) for line in lines if line.strip())
        return [action for action in actions if action is not None]
