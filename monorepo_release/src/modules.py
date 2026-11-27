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

"""Read release modules and their path patterns from the labeler configuration.

The configuration is the `actions/labeler` file, so pull request labels and
release modules share one definition.
"""

import re
import subprocess
from pathlib import Path
from typing import cast, override

import yaml
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode, Node

from .git import git
from .versions import INITIAL_VERSION, module_tag

LABELER_PATH = ".github/labeler.yml"

# YAML tag of the `<<` merge key.
MERGE_TAG = "tag:yaml.org,2002:merge"

# A final dot suffix of one to three characters, such as `.yml`. Labels named
# after a workflow file, such as `bazel.yml`, use `bazel/` as the tag prefix.
LABEL_SUFFIX = re.compile(r"\.[^.]{1,3}\Z")

# Glob syntax that labeler supports but this tool does not: `?`, character
# classes, braces, escapes, and extglobs such as `!(...)` or `@(...)`.
UNSUPPORTED_GLOB = re.compile(r"[?\[\]{}\\]|[!+@*]\(")


class LabelerLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects duplicate mapping keys.

    PyYAML silently keeps the last duplicate key, which would drop a module
    definition without notice. Keys merged with ``<<`` may still be
    overridden, as YAML intends.
    """

    def __init__(self, stream: str) -> None:
        super().__init__(stream)
        # Keys written in each mapping, recorded before merge keys are resolved.
        self._explicit_keys: dict[MappingNode, list[Node]] = {}

    @override
    def flatten_mapping(self, node: MappingNode) -> None:
        # The base class replaces merge keys with the merged entries in place,
        # also in mappings merged into another mapping before their own
        # construction. Only the first call sees the keys as written.
        if node not in self._explicit_keys:
            self._explicit_keys[node] = [
                key for key, _ in node.value if key.tag != MERGE_TAG
            ]
        super().flatten_mapping(node)

    @override
    def construct_mapping(
        self, node: MappingNode, deep: bool = False
    ) -> dict[object, object]:
        # Resolves merge keys through `flatten_mapping`.
        mapping = cast(dict[object, object], super().construct_mapping(node, deep))
        explicit_keys = self._explicit_keys[node]
        keys = {self.construct_object(key, deep=True) for key in explicit_keys}
        if len(keys) != len(explicit_keys):
            raise ConstructorError(
                problem="duplicate mapping key", problem_mark=node.start_mark
            )
        return mapping


def read_modules(root: Path, revision: str) -> dict[str, list[str]]:
    """Read the release modules defined at a revision.

    The configuration is read from the same revision as the commit history,
    so uncommitted edits cannot change the comparison.

    Args:
        root: Repository directory.
        revision: Commit to read ``.github/labeler.yml`` from.

    Returns:
        Path patterns by module name, in configuration order.

    Raises:
        ValueError: The file is missing or uses unsupported syntax, or two
            labels map to the same module.
    """
    try:
        config = git(root, "show", f"{revision}:{LABELER_PATH}")
    except subprocess.CalledProcessError as error:
        raise ValueError(f"{LABELER_PATH} is required at {revision[:12]}") from error
    try:
        contents = cast(object, yaml.load(config, Loader=LabelerLoader))
    except yaml.YAMLError as error:
        raise ValueError(f"{LABELER_PATH}: {error}") from error
    if not isinstance(contents, dict) or not contents:
        raise ValueError(f"{LABELER_PATH} must define at least one module")

    modules: dict[str, list[str]] = {}
    for label, rules in cast(dict[object, object], contents).items():
        if not isinstance(label, str):
            raise ValueError("Label names must be strings")
        name = LABEL_SUFFIX.sub("", label)
        validate_module_name(root, name)
        if name in modules:
            raise ValueError(f"{label}: duplicate release module {name!r}")
        modules[name] = module_paths(label, rules)
    return modules


def module_paths(label: str, rules: object) -> list[str]:
    """Extract the path patterns from the labeler rules of one label.

    Only the shape ``- changed-files: - any-glob-to-any-file: PATHS`` is
    supported. Other labeler conditions cannot be evaluated on commits.

    Raises:
        ValueError: The rules have another shape or contain an unsupported
            pattern.
    """
    changed_files = single_rule(rules, "changed-files", label)
    paths = single_rule(changed_files, "any-glob-to-any-file", label)
    # Labeler accepts a single pattern as well as a list.
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, list) or not paths:
        raise ValueError(f"{label}: expected one or more module paths")
    for path in cast(list[object], paths):
        if not isinstance(path, str) or not is_supported_path(path):
            raise ValueError(f"{label}: unsupported module path {path!r}")
    return cast(list[str], paths)


def single_rule(rules: object, key: str, label: str) -> object:
    """Return the value of ``rules`` if it is a list with one ``{key: value}`` item.

    Raises:
        ValueError: ``rules`` has another shape.
    """
    if isinstance(rules, list) and len(cast(list[object], rules)) == 1:
        rule = cast(list[object], rules)[0]
        if isinstance(rule, dict) and list(cast(dict[object, object], rule)) == [key]:
            return cast(dict[object, object], rule)[key]
    raise ValueError(f"{label}: expected a single {key} rule")


def is_supported_path(path: str) -> bool:
    """Return whether a pattern uses only the supported glob subset.

    Supported are exact paths relative to the repository root, ``*`` within
    a path segment, and ``**`` as a complete segment. ``history.path_regex``
    translates exactly this subset.
    """
    segments = path.split("/")
    return not (
        not path.strip()
        # Negated patterns and comments change the meaning of other patterns.
        or path.startswith(("!", "#"))
        # Rejects absolute paths, `//`, trailing slashes, `.` and `..`.
        or any(segment in {"", ".", ".."} for segment in segments)
        or UNSUPPORTED_GLOB.search(path) is not None
        or any("**" in segment and segment != "**" for segment in segments)
    )


def validate_module_name(root: Path, name: str) -> None:
    """Ensure that ``name`` yields valid release tags.

    Raises:
        ValueError: Git rejects tags with this prefix, or the name would be
            parsed as a command-line option.
    """
    if not name or name.startswith("-"):
        raise ValueError(f"Invalid release module {name!r}")
    try:
        git(root, "check-ref-format", f"refs/tags/{module_tag(name, INITIAL_VERSION)}")
    except subprocess.CalledProcessError as error:
        raise ValueError(f"Invalid release module {name!r}") from error
