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

import importlib.util
from pathlib import Path
from typing import Any

GIB = 1024**3


def _load_module() -> Any:
    module_path = Path(__file__).parents[1] / "third_party" / "precompile_queries.py"
    spec = importlib.util.spec_from_file_location("precompile_queries", module_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


precompile_queries = _load_module()


def _system(tmp_path: Path, available_gib: int, cgroup: str) -> tuple[Path, Path, Path]:
    meminfo = tmp_path / "meminfo"
    meminfo.write_text(
        f"MemTotal: {64 * GIB // 1024} kB\nMemAvailable: {available_gib * GIB // 1024} kB\n"
    )
    self_cgroup = tmp_path / "self_cgroup"
    self_cgroup.write_text(cgroup)
    return meminfo, self_cgroup, tmp_path / "cgroup"


def _limit(group: Path, limit: str, used: int) -> None:
    group.mkdir(parents=True, exist_ok=True)
    (group / "memory.max").write_text(f"{limit}\n")
    (group / "memory.current").write_text(f"{used}\n")


def test_free_memory_without_cgroup_limit_is_the_available_memory(tmp_path: Path):
    # Given a machine with 20 GiB available and no cgroup memory limit
    meminfo, self_cgroup, root = _system(tmp_path, 20, "0::/user/session\n")
    _limit(root / "user" / "session", "max", 0)

    # When the free memory is determined
    free = precompile_queries.free_memory(meminfo, self_cgroup, root)

    # Then it is the available memory of the machine
    assert free == 20 * GIB


def test_free_memory_is_limited_by_an_ancestor_cgroup(tmp_path: Path):
    # Given a CI worker: 20 GiB available, but a parent cgroup limited to
    # 4 GiB, of which 1 GiB is in use
    meminfo, self_cgroup, root = _system(tmp_path, 20, "0::/worker/job\n")
    _limit(root / "worker", str(4 * GIB), 1 * GIB)
    _limit(root / "worker" / "job", "max", 1 * GIB)

    # When the free memory is determined
    free = precompile_queries.free_memory(meminfo, self_cgroup, root)

    # Then it is what is left within that limit
    assert free == 3 * GIB


def test_free_memory_in_a_container_reads_the_root_cgroup(tmp_path: Path):
    # Given a container, which sees its own cgroup as the root, limited to 4 GiB
    meminfo, self_cgroup, root = _system(tmp_path, 20, "0::/\n")
    _limit(root, str(4 * GIB), 0)

    # When the free memory is determined
    free = precompile_queries.free_memory(meminfo, self_cgroup, root)

    # Then the container limit applies
    assert free == 4 * GIB
