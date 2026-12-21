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

from codeql.src.database import (
    bazel_build_command,
    merged_environment,
    production_query,
)
from codeql.src.options import TracedBuild


def traced_build(
    keep_going: bool = False, include_testonly: bool = True
) -> TracedBuild:
    """A traced build with fixed test values."""
    return TracedBuild(
        bazel="/w/bin/bazel",
        targets=("//score/...", "-//score/mock/..."),
        build_configs=("codeql", "qnx"),
        bazel_args=("--jobs=4",),
        keep_going=keep_going,
        include_testonly=include_testonly,
    )


def test_traced_build_bypasses_caches_and_forwards_tracer_environment():
    # Given a build with configs, flags and a tracer environment
    build = traced_build()

    # When the build command is created
    command = bazel_build_command(
        build,
        list(build.targets),
        {"SEMMLE_PRELOAD_libtrace": "x", "LD_PRELOAD": "y"},
        Path("/tmp/db"),
        "42",
        Path("/tmp/events.json"),
    )

    # Then every action runs locally, traced, and writes to the database
    assert command[:2] == ["/w/bin/bazel", "build"]
    assert "--nouse_action_cache" in command and "--disk_cache=" in command
    assert "--action_env=CODEQL_SEED_FORCE_RECOMPILE=42" in command
    assert "--sandbox_writable_path=/tmp/db" in command
    # And the forced flags come after the configured ones, so they win
    assert (
        command.index("--config=codeql")
        < command.index("--config=qnx")
        < command.index("--jobs=4")
        < command.index("--remote_executor=")
        < command.index("--build_event_json_file=/tmp/events.json")
        < command.index("--build_event_publish_all_actions")
    )
    assert command[-5:] == [
        "--action_env=LD_PRELOAD",
        "--action_env=SEMMLE_PRELOAD_libtrace",
        "--",
        "//score/...",
        "-//score/mock/...",
    ]
    assert "--keep_going" not in command
    assert "--skip_incompatible_explicit_targets" not in command


def test_frontend_options_preserve_existing_extractor_options():
    # Given the user and tracer both set frontend options
    key = "CODEQL_EXTRACTOR_CPP_OPTION_FRONTEND_OPTIONS"

    # When the environments are merged
    env = merged_environment(
        {key: "--user-option"}, {key: "--preinclude\n/clang_builtins.h"}
    )

    # Then each option remains a separate argument in CodeQL's array format
    assert env[key].splitlines() == [
        "--preinclude",
        "/clang_builtins.h",
        "--user-option",
    ]


def test_production_targets_skip_incompatible_ones_and_keep_going_is_optional():
    # Given a build of production targets that keeps going
    build = traced_build(include_testonly=False, keep_going=True)

    # When the build command is created
    command = bazel_build_command(
        build, ["//a:x"], {}, Path("/tmp/db"), "42", Path("/tmp/events.json")
    )

    # Then incompatible explicit targets are skipped and failures tolerated
    assert "--skip_incompatible_explicit_targets" in command
    assert "--keep_going" in command


def test_production_query_drops_testonly_and_excluded_targets():
    # Given patterns with an exclusion
    targets = ("//a/...", "//b:x", "-//a/gen/...")

    # When the production query is built
    query = production_query(targets)

    # Then it selects the C/C++ targets without the excluded and testonly ones,
    # and the wildcard skips targets tagged `manual`, like `bazel build`; the
    # regex matches `manual` as a whole entry of the tag list "[a, b]"
    wildcard = '(//a/... except attr(tags, "[\\[ ]manual[,\\]]", //a/...))'
    selected = f'kind("^cc_", ({wildcard} + //b:x) - //a/gen/...)'
    assert query == f"{selected} except attr(testonly, 1, {selected})"
