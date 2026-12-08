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
"""Rule that pre-compiles CodeQL queries of source packs in the build.

`codeql query compile --precompile` writes a `.qlx` file next to each `.ql`
file and auxiliary files to `.codeql/precompiled/` of each pack. CodeQL runs a
query from its `.qlx` file when both are next to the `.ql` file, which saves
compiling it on every run. As outputs of the package that holds the sources,
they are next to the `.ql` files in the runfiles of a binary that has them as
data, and Bazel caches them like any other output.
"""

# The compiler uses all cores and half of the free memory, at least 2 GB (see
# precompile_queries.py). This reserves what it then needs, about 2.5 GB.
def _resources(_os, _inputs_size):
    return {"memory": 2560}

def _strip_suffix(path, suffix):
    """`path` without the trailing `/suffix`."""
    if not path.endswith("/" + suffix):
        fail("{} does not end with /{}".format(path, suffix))
    return path[:-len(suffix) - 1]

def _precompiled_queries_impl(ctx):
    packs = [
        _strip_suffix(file.owner.name, "qlpack.yml")
        for file in ctx.files.srcs
        if file.basename == "qlpack.yml"
    ]
    if not packs:
        fail("srcs of {} contain no qlpack.yml".format(ctx.label))
    queries = [ctx.actions.declare_file(query + "x") for query in ctx.attr.queries]
    precompiled = [
        ctx.actions.declare_directory(pack + "/.codeql/precompiled")
        for pack in packs
    ]

    # The script gets one directory for the sources and one for the outputs,
    # with the same layout below them. Both are derived from the actual paths,
    # which differ between Bazel's repository layouts.
    source = ctx.files.srcs[0]
    if source.owner.package != ctx.label.package:
        fail("srcs of {} must be in its package".format(ctx.label))
    args = ctx.actions.args()
    args.add("--codeql", ctx.file.codeql)
    args.add("--libraries", ctx.file.libraries_qlpack.dirname + "/.codeql/libraries")
    args.add("--sources", _strip_suffix(source.path, source.owner.name))
    args.add("--outputs", _strip_suffix(queries[0].path, ctx.attr.queries[0] + "x"))
    args.add_all(packs, before_each = "--pack")
    args.add_all(ctx.attr.queries)
    ctx.actions.run(
        executable = ctx.executable._script,
        arguments = [args],
        inputs = depset(ctx.files.srcs + ctx.files.libraries + [ctx.file.libraries_qlpack]),
        outputs = queries + precompiled,
        # The CLI finds its Java runtime and extractors next to the executable.
        tools = depset(
            [ctx.file.codeql],
            transitive = [ctx.attr.codeql[DefaultInfo].default_runfiles.files],
        ),
        resource_set = _resources,
        mnemonic = "CodeQLPrecompile",
        progress_message = "Pre-compiling %d CodeQL queries of %%{label}" % len(queries),
    )
    files = depset(queries + precompiled)
    return [DefaultInfo(files = files, runfiles = ctx.runfiles(transitive_files = files))]

precompiled_queries = rule(
    implementation = _precompiled_queries_impl,
    doc = "Pre-compiles `queries` of the source packs in `srcs`, which are in this package.",
    attrs = {
        "codeql": attr.label(
            mandatory = True,
            allow_single_file = True,
            cfg = "exec",
            doc = "The CodeQL CLI: its executable, with the rest of the bundle as runfiles.",
        ),
        "libraries": attr.label(
            mandatory = True,
            doc = "Files of a pre-compiled pack whose `.codeql/libraries/` holds the dependencies of `packs`.",
        ),
        "libraries_qlpack": attr.label(
            mandatory = True,
            allow_single_file = True,
            doc = "`qlpack.yml` of that pre-compiled pack.",
        ),
        "queries": attr.string_list(
            mandatory = True,
            allow_empty = False,
            doc = "Package-relative paths of the `.ql` files to pre-compile.",
        ),
        "srcs": attr.label_list(
            allow_files = True,
            allow_empty = False,
            mandatory = True,
            doc = "All files of the source packs, each with its `qlpack.yml`.",
        ),
        "_script": attr.label(
            default = Label("//codeql/third_party:precompile_queries"),
            executable = True,
            cfg = "exec",
        ),
    },
)
