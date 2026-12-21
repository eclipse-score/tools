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
"""CodeQL database of a traced `bazel build`.

CodeQL's tracer is injected into every process of the build (`LD_PRELOAD`).
It extracts dynamically linked compilers itself; the tracer configuration
`bazel_launchers.lua` adds the statically linked ones through Bazel's action
launchers. The database holds what Bazel compiles; the build events of the
traced build tell what that was (see `extraction`).
"""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .build_events import CompileAction, compile_actions
from .options import Tools, TracedBuild

# Forces the traced build to execute every action, a cache hit would not be traced.
CACHE_BYPASS_FLAGS = [
    "--nouse_action_cache",
    "--noremote_accept_cached",
    "--noremote_upload_local_results",
    "--disk_cache=",
    "--platform_suffix=codeql",
]


def merged_environment(
    base: dict[str, str], tracer_env: dict[str, str]
) -> dict[str, str]:
    """Environment of the traced processes: the tracer variables prepended to `base`."""
    env = dict(base)
    for key, value in tracer_env.items():
        # Array-valued extractor options are separated by newlines.
        separator = (
            "\n" if key == "CODEQL_EXTRACTOR_CPP_OPTION_FRONTEND_OPTIONS" else ":"
        )
        env[key] = f"{value}{separator}{env[key]}" if key in env else value
    return env


def bazel_build_command(
    build: TracedBuild,
    targets: list[str],
    tracer_env: dict[str, str],
    database: Path,
    seed: str,
    build_events: Path,
) -> list[str]:
    """Command line of the traced build.

    The tracer variables are forwarded into the actions, the database is
    writable from inside the sandbox, and `seed` changes the action keys, so no
    earlier result is reused. Every executed action goes to `build_events`.
    """
    return [
        build.bazel,
        "build",
        # Query results are explicit labels; wildcards would skip incompatible
        # targets silently.
        *([] if build.include_testonly else ["--skip_incompatible_explicit_targets"]),
        *(["--keep_going"] if build.keep_going else []),
        *CACHE_BYPASS_FLAGS,
        "--stamp",
        f"--action_env=CODEQL_SEED_FORCE_RECOMPILE={seed}",
        f"--sandbox_writable_path={database}",
        *(f"--config={config}" for config in build.build_configs),
        *build.bazel_args,
        # Remote workers have neither the tracer nor the database.
        "--remote_executor=",
        # After `bazel_args`, which must not turn them off.
        f"--build_event_json_file={build_events}",
        "--build_event_publish_all_actions",
        *(f"--action_env={key}" for key in sorted(tracer_env)),
        "--",
        *targets,
    ]


def query_pattern(pattern: str) -> str:
    """A target pattern as a query expression.

    Like `bazel build`, a wildcard pattern skips targets tagged `manual`, while
    an explicitly named target is kept.
    """
    package, _, name = pattern.partition(":")
    if package.endswith("...") or name in ("all", "*", "all-targets"):
        # `bazel query` matches `tags` as the text "[tag1, tag2]"; the regex
        # matches `manual` only as a whole entry, not inside e.g. `manual-x`.
        return f'({pattern} except attr(tags, "[\\[ ]manual[,\\]]", {pattern}))'
    else:
        return pattern


def production_query(targets: tuple[str, ...]) -> str:
    """Bazel query for the `cc_*` rule targets in `targets` that are not `testonly`."""
    positive = " + ".join(query_pattern(t) for t in targets if not t.startswith("-"))
    negative = "".join(f" - {t[1:]}" for t in targets if t.startswith("-"))
    selected = f'kind("^cc_", ({positive}){negative})'
    return f"{selected} except attr(testonly, 1, {selected})"


def build_targets(build: TracedBuild, workspace: Path) -> list[str]:
    """Targets of the traced build: the patterns as given, or their production targets."""
    if build.include_testonly:
        labels = list(build.targets)
    else:
        result = subprocess.run(
            [build.bazel, "query", production_query(build.targets), "--output=label"],
            cwd=workspace,
            capture_output=True,
            text=True,
            check=True,
        )
        labels = result.stdout.split()
        if not labels:
            raise RuntimeError(f"No non-testonly targets in {list(build.targets)}")
    return labels


def create_database(
    tools: Tools,
    build: TracedBuild,
    codescanning_config: Path,
    workspace: Path,
    database: Path,
) -> list[CompileAction]:
    """Create and finalize the database of a traced build, overwriting `database`.

    A failed build fails the run, unless `keep_going` is set. Returns the
    compile actions that the build executed.
    """
    targets = build_targets(build, workspace)
    builtin_declarations = Path(__file__).with_name("clang_builtins.h").resolve()
    subprocess.run(
        [
            tools.codeql,
            "database",
            "init",
            "--overwrite",
            "--begin-tracing",
            f"--extra-tracing-config={tools.tracing_config}",
            # The frontend reads the declarations only during extraction, so
            # Clang still compiles the original sources with its own builtins.
            "--extractor-option=cpp.frontend_options=--preinclude",
            f"--extractor-option=cpp.frontend_options={builtin_declarations}",
            "--language=cpp",
            f"--codescanning-config={codescanning_config}",
            f"--source-root={workspace}",
            "--",
            database,
        ],
        check=True,
    )
    tracer_env = json.loads(
        (database / "temp/tracingEnvironment/start-tracing.json").read_text(
            encoding="utf-8"
        )
    )
    env = merged_environment(dict(os.environ), tracer_env)

    # Converts every coding-standards.y(a)ml (deviations) and indexes it into the database.
    subprocess.run(
        [tools.process_config, f"--working-dir={workspace}"],
        env=env,
        cwd=workspace,
        check=True,
    )

    seed = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
    # /tmp is fine here, unlike for the database: Bazel itself writes the build
    # events. The database is written by the build steps, and in Bazel's sandbox
    # they have their own private /tmp.
    with tempfile.TemporaryDirectory(prefix="codeql_build_events_") as tmp:
        build_events = Path(tmp) / "build_events.json"
        command = bazel_build_command(
            build, targets, tracer_env, database, seed, build_events
        )
        returncode = subprocess.run(command, env=env, cwd=workspace).returncode
        # Without build events, Bazel stopped before the build, e.g. on an
        # unknown option; keep_going does not help then.
        if returncode and (not build.keep_going or not build_events.exists()):
            raise subprocess.CalledProcessError(returncode, command)
        elif returncode:
            print(
                f"WARNING: traced build exited with {returncode}; analysing what was built",
                file=sys.stderr,
            )
        actions = compile_actions(build_events)

    subprocess.run(
        [tools.codeql, "database", "finalize", "-j=0", "--", database], check=True
    )
    return actions
