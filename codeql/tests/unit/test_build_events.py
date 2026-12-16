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

from codeql.src.build_events import CompileAction, compile_actions

GCC = "external/gcc_pkg/bin/x86_64-unknown-linux-gnu-g++"


def action_event(
    mnemonic: str, label: str, success: bool, *command: str
) -> dict[str, Any]:
    """An `ActionExecuted` build event, as `--build_event_publish_all_actions` writes it."""
    return {
        "id": {"actionCompleted": {"primaryOutput": "bazel-out/x.o", "label": label}},
        "action": {
            "success": success,
            "label": label,
            "type": mnemonic,
            "commandLine": list(command),
        },
    }


def test_compile_actions_are_read_from_the_build_events(tmp_path: Path):
    # Given the build events of a build that compiled, failed to compile and linked
    events: list[dict[str, Any]] = [
        {"id": {"started": {}}, "started": {"command": "build"}},
        action_event(
            "CppCompile", "//a:lib", True, GCC, "-c", "a/lib.cpp", "-o", "a/lib.o"
        ),
        action_event("CppCompile", "//a:bad", False, GCC, "-c", "a/bad.cpp"),
        action_event("CppLink", "//a:lib", True, GCC, "-shared", "-o", "a/lib.so"),
    ]
    build_events = tmp_path / "build_events.json"
    build_events.write_text("".join(json.dumps(event) + "\n" for event in events))

    # When the compile actions are read
    actions = compile_actions(build_events)

    # Then each compile action comes with its source file and success, the link is left out
    assert actions == [
        CompileAction("//a:lib", "a/lib.cpp", succeeded=True),
        CompileAction("//a:bad", "a/bad.cpp", succeeded=False),
    ]


def test_a_compile_action_without_source_file_is_left_out(tmp_path: Path):
    # Given a compile action without `-c`, and one whose `-c` is the last argument
    events = [
        action_event("CppCompile", "//a:x", True, GCC, "-E", "a/x.cpp"),
        action_event("CppCompile", "//a:y", True, GCC, "-c"),
    ]
    build_events = tmp_path / "build_events.json"
    build_events.write_text("".join(json.dumps(event) + "\n" for event in events))

    # When / Then neither is a compile action of a source file
    assert compile_actions(build_events) == []


def test_compile_actions_with_parameter_files_are_not_silently_discarded(
    tmp_path: Path,
):
    """An action may hide its source argument inside a compiler parameter file."""
    events = [action_event("CppCompile", "//a:lib", True, GCC, "@params")]
    build_events = tmp_path / "build_events.json"
    build_events.write_text("".join(json.dumps(event) + "\n" for event in events))

    assert compile_actions(build_events) == [CompileAction("//a:lib", None, True)]


def test_compile_actions_of_build_tools_are_left_out(tmp_path: Path):
    # Given one source compiled for the product and for a build tool
    product = action_event("CppCompile", "//a:lib", True, GCC, "-c", "a/lib.cpp")
    product["id"]["actionCompleted"]["configuration"] = {"id": "target"}
    tool = action_event("CppCompile", "//a:lib", True, "gcc", "-c", "a/lib.cpp")
    tool["id"]["actionCompleted"]["configuration"] = {"id": "exec"}
    events = [
        tool,
        product,
        {"id": {"configuration": {"id": "target"}}, "configuration": {"cpu": "k8"}},
        {"id": {"configuration": {"id": "exec"}}, "configuration": {"isTool": True}},
    ]
    build_events = tmp_path / "build_events.json"
    build_events.write_text("".join(json.dumps(event) + "\n" for event in events))

    # When / Then only the one for the product is returned
    assert compile_actions(build_events) == [
        CompileAction("//a:lib", "a/lib.cpp", succeeded=True)
    ]
