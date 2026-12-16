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
"""Compile the diagnostic query pack using the pinned CodeQL bundle."""

def _compiled_pack_impl(ctx):
    # The bundle contains the matching QL libraries. Include its runfiles as
    # inputs, not only the CLI launcher: the launcher resolves those libraries
    # relative to itself and compilation must work inside the Bazel sandbox.
    cli = ctx.attr._codeql[DefaultInfo]
    launcher = ctx.file._codeql
    output = ctx.actions.declare_directory(ctx.label.name)
    ctx.actions.run_shell(
        inputs = depset(ctx.files.srcs, transitive = [cli.files, cli.default_runfiles.files]),
        outputs = [output],
        arguments = [launcher.path, ctx.file.pack.path, output.path],
        command = """\
set -eu
# CodeQL must not inherit user configuration or write its cache into the real
# home directory. The action's private temporary directory is discarded after
# compilation; the pack directory is the only declared output.
export HOME="$(mktemp -d "${TMPDIR:-/tmp}/codeql-pack.XXXXXXXX")"
trap 'rm -rf "$HOME"' EXIT
# Action inputs are symlinks. CodeQL's pack builder skips symlinks while
# copying pack sources, so stage real copies before invoking it.
mkdir "$HOME/src"
cp -L "$(dirname "$2")/ExtractedCompilations.ql" "$2" "$HOME/src/"
"$1" pack create --output="$HOME/pack" -- "$HOME/src"
# CodeQL writes <scope>/<name>/<version>. Expose the pack itself as the Bazel
# output so consumers do not have to repeat its name and version from qlpack.yml.
mkdir -p "$3"
cp -a "$HOME"/pack/*/*/*/. "$3"/
""",
        mnemonic = "CodeQLCompileDiagnostics",
        progress_message = "Compiling CodeQL diagnostic queries",
    )
    return [DefaultInfo(files = depset([output]))]

compiled_pack = rule(
    implementation = _compiled_pack_impl,
    attrs = {
        "srcs": attr.label_list(allow_files = True, mandatory = True),
        "pack": attr.label(allow_single_file = [".yml"], mandatory = True),
        "_codeql": attr.label(default = Label("@codeql_bundle//:cli"), allow_single_file = True),
    },
    doc = "Build a reusable diagnostic pack from the queries and pinned CodeQL libraries.",
)
