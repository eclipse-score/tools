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

from dataclasses import fields
from pathlib import Path

from codeql.src.coding_standards import recategorize_sarif
from codeql.src.options import Tools


def test_recategorization_needs_the_top_level_key(tmp_path: Path):
    # Given a config that mentions recategorizations only in a comment
    config = tmp_path / "coding-standards.yml"
    config.write_text("# guideline-recategorizations: none yet\ndeviations: []\n")
    missing = Path("/does/not/exist")
    tools = Tools(
        **{field.name: missing for field in fields(Tools) if field.name != "packs"},
        packs={},
    )

    # When / Then the recategorization script is not run
    recategorize_sarif(tools, config, tmp_path / "codeql.sarif")
