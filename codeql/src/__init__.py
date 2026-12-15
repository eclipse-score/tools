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
"""Modules of the `codeql_analysis` run.

`cli` parses the arguments into `options` and runs the steps: `database`
creates the database of a traced build, `analysis` runs the query pack,
`coding_standards` applies recategorizations and writes the compliance reports,
and `sarif` normalizes the result. See "Architecture" in the README.
"""
