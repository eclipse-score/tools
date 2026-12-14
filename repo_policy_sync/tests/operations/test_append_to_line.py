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

from pathlib import Path

import pytest

from repo_policy_sync.src.engine import apply_policy, evaluate_policy
from repo_policy_sync.src.errors import PolicyError, RepoPolicySyncError
from repo_policy_sync.src.models import AppendToLine, Change, Policy
from repo_policy_sync.src.policy import load_policy

TARGET = Path("config.txt")


def _policy(**overrides: object) -> Policy:
    values: dict[str, object] = {
        "path": TARGET,
        "token": "extra",
        "line_globs": ("targets: *", "targets:"),
        "line": "targets: extra",
        "comment_prefix": "#",
    }
    values.update(overrides)
    operation = AppendToLine(**values)  # type: ignore[arg-type]
    return Policy("example", "Example", None, None, (operation,))


def test_appends_the_token_and_keeps_existing_content(fake_repo: Path) -> None:
    (fake_repo / TARGET).write_text("name: x\ntargets: a b\n")

    evaluation = apply_policy(fake_repo, _policy())

    assert evaluation.changes == (Change(TARGET, "append 'extra' to 'targets: a b'"),)
    assert (fake_repo / TARGET).read_text() == "name: x\ntargets: a b extra\n"
    assert apply_policy(fake_repo, _policy()).changes == ()


def test_appends_the_token_to_every_selected_line(fake_repo: Path) -> None:
    (fake_repo / TARGET).write_text("targets: a\ntargets: b extra\ntargets:\n")

    apply_policy(fake_repo, _policy())

    assert (fake_repo / TARGET).read_text() == (
        "targets: a extra\ntargets: b extra\ntargets: extra\n"
    )


def test_a_longer_word_is_not_the_token(fake_repo: Path) -> None:
    (fake_repo / TARGET).write_text("targets: extra-long\n")

    apply_policy(fake_repo, _policy())

    assert (fake_repo / TARGET).read_text() == "targets: extra-long extra\n"


def test_appends_the_line_when_no_line_is_selected(fake_repo: Path) -> None:
    (fake_repo / TARGET).write_text("# targets: old\nname: x\n")

    evaluation = apply_policy(fake_repo, _policy())

    assert evaluation.changes == (Change(TARGET, "add 'targets: extra'"),)
    assert (fake_repo / TARGET).read_text() == (
        "# targets: old\nname: x\ntargets: extra\n"
    )


def test_creates_a_missing_file(fake_repo: Path) -> None:
    apply_policy(fake_repo, _policy())

    assert (fake_repo / TARGET).read_text() == "targets: extra\n"


def test_keeps_a_token_before_an_inline_comment(fake_repo: Path) -> None:
    (fake_repo / TARGET).write_text("targets: a extra # note\n")

    assert evaluate_policy(fake_repo, _policy()).changes == ()


def test_rejects_a_token_after_an_inline_comment(fake_repo: Path) -> None:
    (fake_repo / TARGET).write_text("targets: a # extra\n")

    with pytest.raises(RepoPolicySyncError, match="inline comment"):
        evaluate_policy(fake_repo, _policy())


def test_without_comment_prefix_a_hash_has_no_meaning(fake_repo: Path) -> None:
    (fake_repo / TARGET).write_text("targets: a #b\n")

    apply_policy(fake_repo, _policy(comment_prefix=None))

    assert (fake_repo / TARGET).read_text() == "targets: a #b extra\n"


def test_rejects_a_directory_target(fake_repo: Path) -> None:
    (fake_repo / TARGET).mkdir()

    with pytest.raises(RepoPolicySyncError, match="must be a file"):
        evaluate_policy(fake_repo, _policy())


def test_loads_the_operation_from_a_policy_file(fake_repo: Path) -> None:
    policy_path = fake_repo / "example" / "policy.yml"
    policy_path.parent.mkdir()
    policy_path.write_text(
        """title: Example
ensure:
  - type: append_to_line
    path: config.txt
    token: extra
    line_globs: ["targets: *"]
    line: "targets: extra"
    comment_prefix: "#"
"""
    )

    (operation,) = load_policy(policy_path).ensure

    assert isinstance(operation, AppendToLine)
    # Why str(): pyfakefs gives its own Path class, which never equals a real Path.
    assert str(operation.path) == str(TARGET)
    assert operation.token == "extra"
    assert operation.line_globs == ("targets: *",)
    assert operation.line == "targets: extra"
    assert operation.comment_prefix == "#"


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ('token: "a b"\n    line_globs: ["x *"]\n    line: x a', "whitespace"),
        ("token: a\n    line_globs: []\n    line: x a", "must not be empty"),
        ('token: a\n    line_globs: ["x *"]\n    line: y a', "line must match"),
        ('token: a\n    line_globs: ["x *"]\n    line: x b', "line must match"),
    ],
)
def test_rejects_invalid_configuration(
    fake_repo: Path, fields: str, message: str
) -> None:
    policy_path = fake_repo / "example" / "policy.yml"
    policy_path.parent.mkdir()
    policy_path.write_text(
        f"""title: Example
ensure:
  - type: append_to_line
    path: example.txt
    {fields}
"""
    )

    with pytest.raises(PolicyError, match=message):
        load_policy(policy_path)
