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
"""Pre-compile CodeQL queries of source packs; the action of `precompiled_queries`.

`codeql query compile --precompile` writes a `.qlx` file next to each `.ql`
file and auxiliary files to `.codeql/precompiled/` of each pack. As a build
action must not write into its inputs, it compiles a copy of the packs and
copies these results to the outputs, which have the layout of the sources.
"""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

# The compiler needs about this much; more makes it faster.
MIN_RAM_MB = 2048


def free_memory(meminfo: Path, cgroup: Path, cgroup_root: Path) -> int:
    """Bytes that are free for this process, within the limits of its cgroups.

    Containers and CI workers limit memory with cgroups (v2), which
    /proc/meminfo does not show.
    """
    free = next(
        int(line.split()[1]) * 1024
        for line in meminfo.read_text().splitlines()
        if line.startswith("MemAvailable:")
    )
    # cgroup v2 has the line "0::/<path>"; each cgroup up to the root can
    # have a limit.
    own = next(
        (
            Path(line.removeprefix("0::/"))
            for line in cgroup.read_text().splitlines()
            if line.startswith("0::/")
        ),
        None,
    )
    for group in (own, *own.parents) if own is not None else ():
        limit = cgroup_root / group / "memory.max"
        if limit.exists() and limit.read_text().strip() != "max":
            used = int((cgroup_root / group / "memory.current").read_text())
            free = min(free, int(limit.read_text()) - used)
    return free


def ram_mb() -> int:
    """RAM for the compiler: half of the free memory, at least MIN_RAM_MB.

    The other half is for the actions that Bazel runs alongside. Without
    --ram, CodeQL leaves the heap to the JVM, which takes a quarter of the
    memory: it runs out of memory under a limit of 4 GB
    (https://github.com/github/codeql/issues/23404).
    """
    free = free_memory(
        Path("/proc/meminfo"), Path("/proc/self/cgroup"), Path("/sys/fs/cgroup")
    )
    return max(MIN_RAM_MB, free // 2 // 1024**2)


def parse_args() -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codeql", type=Path, required=True, help="CodeQL CLI")
    parser.add_argument(
        "--libraries",
        type=Path,
        required=True,
        help="Directory with the library packs that the queries depend on",
    )
    parser.add_argument(
        "--sources",
        type=Path,
        required=True,
        help="Directory that the pack and query paths are relative to",
    )
    parser.add_argument(
        "--outputs",
        type=Path,
        required=True,
        help="Directory to write the results to, in the layout of --sources",
    )
    parser.add_argument(
        "--pack",
        action="append",
        required=True,
        help="Pack directory, relative to --sources",
    )
    parser.add_argument("queries", nargs="+", help=".ql file, relative to --sources")
    return parser.parse_args()


def main() -> None:
    """Compile the queries in a copy of the packs and copy the results out."""
    args = parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        home = work / "home"
        home.mkdir()
        for pack in args.pack:
            shutil.copytree(args.sources / pack, work / pack)
        # The sources can be read-only, but CodeQL writes into the copy.
        for directory, _, _ in os.walk(work):
            Path(directory).chmod(0o755)
        subprocess.run(
            [
                args.codeql.resolve(),
                "query",
                "compile",
                "--precompile",
                "--threads=0",
                f"--ram={ram_mb()}",
                f"--additional-packs={args.libraries.resolve()}",
                *args.queries,
            ],
            cwd=work,
            # Keeps CodeQL from reading user configuration and writing caches
            # outside the action.
            env={**os.environ, "HOME": str(home)},
            check=True,
        )
        for query in args.queries:
            shutil.copyfile(work / f"{query}x", args.outputs / f"{query}x")
        for pack in args.pack:
            precompiled = Path(pack, ".codeql", "precompiled")
            shutil.copytree(
                work / precompiled, args.outputs / precompiled, dirs_exist_ok=True
            )


if __name__ == "__main__":
    main()
