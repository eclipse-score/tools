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
from unittest.mock import Mock

import pytest

from codeql.src import extraction
from codeql.src.build_events import CompileAction
from codeql.src.options import Analysis, Tools


def analysis_at(output_dir: Path) -> Analysis:
    """Analysis options for an extraction check in the temporary directory."""
    return Analysis((), output_dir, None, None, output_dir, "codeql")


def tools_at(path: Path) -> Tools:
    """Tool locations unused by the mocked extraction query."""
    return Tools(
        codeql=path,
        packs={},
        process_config=path,
        recategorize=path,
        analysis_report=path,
        coding_standards_schema=path,
        sarif_schema=path,
        coding_standards_sources=path,
        tracing_config=path,
        compilations_query=path,
    )


def test_aborted_compilation_fails_and_reports_the_cause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        extraction,
        "query_compilations",
        Mock(
            return_value={
                "compilers": {"tuples": [["gcc", 1]]},
                "compiledFiles": {"tuples": [["/src/a.cpp", "cannot open cstdint"]]},
            }
        ),
    )
    tools = tools_at(tmp_path)
    analysis = analysis_at(tmp_path)
    with pytest.raises(extraction.ExtractionError, match="a.cpp: cannot open cstdint"):
        extraction.check_extraction(tools, analysis, tmp_path)
    assert (tmp_path / "analysis_reports/codeql.extraction.json").is_file()


def test_database_without_traced_compiler_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        extraction,
        "query_compilations",
        Mock(
            return_value={
                "compilers": {"tuples": []},
                "compiledFiles": {"tuples": []},
            }
        ),
    )
    tools = tools_at(tmp_path)
    analysis = analysis_at(tmp_path)
    with pytest.raises(extraction.ExtractionError, match="No compilation was traced"):
        extraction.check_extraction(tools, analysis, tmp_path)


def test_missing_compilation_fails_even_when_other_files_were_extracted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A partly traced build must not pass just because one compiler was seen."""
    monkeypatch.setattr(
        extraction,
        "query_compilations",
        Mock(
            return_value={
                "compilers": {"tuples": [["gcc", 1]]},
                "compiledFiles": {"tuples": [[str(tmp_path / "seen.cpp"), ""]]},
            }
        ),
    )
    actions = [
        CompileAction("//:seen", "seen.cpp", True),
        CompileAction("//:missing", "missing.cpp", True),
    ]
    tools = tools_at(tmp_path)
    with pytest.raises(extraction.ExtractionError, match="//:missing missing.cpp"):
        extraction.check_extraction(
            tools, analysis_at(tmp_path), tmp_path, actions, tmp_path
        )


def test_parameter_file_cannot_hide_a_compile_action(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The check fails even if other actions have extractable source arguments."""
    monkeypatch.setattr(
        extraction,
        "query_compilations",
        Mock(
            return_value={
                "compilers": {"tuples": [["gcc", 1]]},
                "compiledFiles": {"tuples": [[str(tmp_path / "seen.cpp"), ""]]},
            }
        ),
    )
    actions = [
        CompileAction("//:seen", "seen.cpp", True),
        CompileAction("//:unknown", None, True),
    ]
    tools = tools_at(tmp_path)
    with pytest.raises(extraction.ExtractionError, match="parameter file"):
        extraction.check_extraction(
            tools, analysis_at(tmp_path), tmp_path, actions, tmp_path
        )
