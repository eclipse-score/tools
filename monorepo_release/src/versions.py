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

"""Parse release tags and derive semantic versions from commit messages."""

import re
from enum import IntEnum

type Version = tuple[int, int, int]
"""Semantic version as ``(major, minor, patch)``."""

INITIAL_VERSION: Version = (0, 0, 1)
"""Version of the first release of a module."""

# `vMAJOR.MINOR.PATCH` without leading zeros. Pre-release and build suffixes
# such as `-rc.1` do not match, so those tags never become a comparison base.
STABLE_VERSION = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")

# Conventional Commit header `type(scope)!: `. The scope is optional, and
# `!` marks a breaking change.
CONVENTIONAL_HEADER = re.compile(
    r"^(?P<type>[a-z]+)(?:\([^()\r\n]+\))?(?P<breaking>!)?:[ \t]+", re.IGNORECASE
)

# Conventional Commit footer that marks a breaking change. The token must be
# uppercase. `BREAKING-CHANGE` is a synonym.
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE:[ \t]", re.MULTILINE)

# Commit types that never require a release on their own.
MAINTENANCE_TYPES = {"chore", "test", "ci"}


class ReleaseBump(IntEnum):
    """Version component a change increments.

    The values are ordered by significance, so ``max()`` over several
    commits yields the bump for the whole release.
    """

    NONE = 0
    """Maintenance change that does not require a release."""
    PATCH = 1
    MINOR = 2
    MAJOR = 3


def release_bump(subject: str, body: str) -> ReleaseBump:
    """Classify a commit message by the version bump it requires.

    A ``!`` in the header or a ``BREAKING CHANGE:`` footer in the body marks
    a breaking change, whatever the commit type. Subjects without a
    Conventional Commit header count as patches, so unconventional changes
    still appear in a release.
    """
    header = CONVENTIONAL_HEADER.match(subject)
    if BREAKING_FOOTER.search(body):
        return ReleaseBump.MAJOR
    elif header is None:
        return ReleaseBump.PATCH
    elif header["breaking"]:
        return ReleaseBump.MAJOR
    elif header["type"].lower() in MAINTENANCE_TYPES:
        return ReleaseBump.NONE
    elif header["type"].lower() == "feat":
        return ReleaseBump.MINOR
    else:
        return ReleaseBump.PATCH


def bump_version(version: Version, bump: ReleaseBump) -> Version:
    """Return the version that follows ``version`` for the given bump.

    Raises:
        ValueError: ``bump`` is ``ReleaseBump.NONE``.
    """
    major, minor, patch = version
    if bump is ReleaseBump.MAJOR:
        return major + 1, 0, 0
    elif bump is ReleaseBump.MINOR:
        return major, minor + 1, 0
    elif bump is ReleaseBump.PATCH:
        return major, minor, patch + 1
    else:
        raise ValueError("Maintenance changes do not produce a release")


def module_tag(module: str, version: Version) -> str:
    """Return the release tag, such as ``bazel/v1.2.3``, for a module version."""
    major, minor, patch = version
    return f"{module}/v{major}.{minor}.{patch}"


def is_module_tag(tag: str, module: str) -> bool:
    """Return whether a tag belongs to a module, whatever its version format.

    Unlike ``tag_version``, this also accepts pre-releases and other suffixes,
    such as ``bazel/v1.3.0-rc.1``. Tags of a nested module, such as
    ``bazel/tools/v1.0.0`` for ``bazel``, do not belong to it.
    """
    version = tag.removeprefix(f"{module}/")
    return version != tag and "/" not in version


def tag_version(tag: str, *, module: str | None = None) -> Version | None:
    """Return the stable version that a tag names.

    Args:
        tag: Tag name, such as ``bazel/v1.2.3`` or ``v1.2.3``.
        module: If given, accept only tags of this module, such as
            ``bazel/v1.2.3``. Otherwise accept only repository tags without
            a module prefix, such as ``v1.2.3``.

    Returns:
        The version, or ``None`` if the tag is not a stable release of the
        requested kind.
    """
    prefix = "" if module is None else f"{module}/"
    match = (
        STABLE_VERSION.fullmatch(tag.removeprefix(prefix))
        if tag.startswith(prefix)
        else None
    )
    if match is None:
        return None
    else:
        return int(match[1]), int(match[2]), int(match[3])


def latest_stable_tag(tags: list[str], *, module: str | None = None) -> str | None:
    """Return the tag with the highest stable version, compared numerically.

    ``module`` selects module or repository tags as in ``tag_version``.
    Returns ``None`` if no tag qualifies.
    """
    versions = [
        (version, tag)
        for tag in tags
        if (version := tag_version(tag, module=module)) is not None
    ]
    return max(versions)[1] if versions else None
