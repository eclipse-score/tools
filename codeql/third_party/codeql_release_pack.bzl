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
"""Repository rules for the github/codeql-coding-standards release.

Every release publishes a `coding-standards-codeql-packs.zip` asset with one
pre-compiled pack per standard and for the shared and report queries (`.qlx`
queries, suites and all library dependencies under `.codeql/libraries/`). Using
them avoids compiling queries and keeps the analysis pinned by sha256.
"""

def _extract_packs(repository_ctx, packs):
    """Extracts the `packs` (directory: tarball in the zip) of the release zip."""
    repository_ctx.download(
        url = repository_ctx.attr.packs_urls,
        output = "_packs.zip",
        sha256 = repository_ctx.attr.packs_sha256,
    )
    repository_ctx.extract(archive = "_packs.zip", output = "_packs")
    for directory, tarball in packs.items():
        repository_ctx.delete(directory)
        repository_ctx.extract(archive = "_packs/" + tarball, output = directory)
    repository_ctx.delete("_packs.zip")
    repository_ctx.delete("_packs")

def _reproducible(repository_ctx):
    """Lets Bazel share the repository between output bases (--repo_contents_cache).

    Its contents depend only on the attributes, as all downloads are pinned by
    sha256. Bazel 7 has no repo_metadata.
    """
    if hasattr(repository_ctx, "repo_metadata"):
        return repository_ctx.repo_metadata(reproducible = True)
    return None

_PACKS_ATTRS = {
    "packs_sha256": attr.string(
        mandatory = True,
        doc = "Expected sha256 of the coding-standards-codeql-packs.zip release asset.",
    ),
    "packs_urls": attr.string_list(
        mandatory = True,
        doc = "URL(s) of the coding-standards-codeql-packs.zip release asset.",
    ),
}

def _codeql_release_pack_impl(repository_ctx):
    _extract_packs(repository_ctx, {"pack": repository_ctx.attr.pack_tarball})
    repository_ctx.file(
        "BUILD.bazel",
        """\
filegroup(
    name = "pack",
    srcs = glob(["pack/**", "pack/.codeql/**"], allow_empty = False),
    visibility = ["//visibility:public"],
)

exports_files(["pack/qlpack.yml"])
""",
    )
    return _reproducible(repository_ctx)

codeql_release_pack = repository_rule(
    implementation = _codeql_release_pack_impl,
    doc = "Downloads and unpacks one pre-compiled coding-standards CodeQL pack.",
    attrs = _PACKS_ATTRS | {
        "pack_tarball": attr.string(
            mandatory = True,
            doc = "Name of the per-standard .tgz inside the zip, e.g. misra-cpp-coding-standards.tgz.",
        ),
    },
)

def _codeql_coding_standards_impl(repository_ctx):
    repository_ctx.download_and_extract(
        url = repository_ctx.attr.urls,
        sha256 = repository_ctx.attr.sha256,
        # Bazel 7 knows only this spelling.
        stripPrefix = repository_ctx.attr.strip_prefix,
    )
    _extract_packs(repository_ctx, repository_ctx.attr.packs)
    # A copy, not a symlink, as `http_archive` does: `bazel vendor` would keep
    # a symlink into this checkout.
    repository_ctx.file("BUILD.bazel", repository_ctx.read(repository_ctx.attr.build_file))
    return _reproducible(repository_ctx)

codeql_coding_standards = repository_rule(
    implementation = _codeql_coding_standards_impl,
    doc = """The coding-standards sources, with some source packs replaced by their pre-compiled release packs.

The scripts of the sources, such as the compliance reports, run queries from
fixed paths in the sources. With the release packs there, CodeQL runs their
pre-compiled `.qlx` files instead of compiling the queries on every run.
""",
    attrs = _PACKS_ATTRS | {
        "build_file": attr.label(
            mandatory = True,
            allow_single_file = True,
            doc = "BUILD file of the repository.",
        ),
        "packs": attr.string_dict(
            mandatory = True,
            doc = "Source pack directory to the .tgz inside the zip that replaces it.",
        ),
        "sha256": attr.string(
            mandatory = True,
            doc = "Expected sha256 of the source archive.",
        ),
        "strip_prefix": attr.string(doc = "Directory prefix to strip from the source archive."),
        "urls": attr.string_list(
            mandatory = True,
            doc = "URL(s) of the source archive.",
        ),
    },
)
