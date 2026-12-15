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
"""Entry point for `python -m codeql` and the `py_binary` of the macro.

The absolute import keeps working when Python runs this file as `__main__`
without its package.
"""

import sys

from codeql.src.cli import main

if __name__ == "__main__":
    sys.exit(main())
