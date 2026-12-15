// *******************************************************************************
// Copyright (c) 2026 Contributors to the Eclipse Foundation
//
// See the NOTICE file(s) distributed with this work for additional
// information regarding copyright ownership.
//
// This program and the accompanying materials are made available under the
// terms of the Apache License Version 2.0 which is available at
// https://www.apache.org/licenses/LICENSE-2.0
//
// SPDX-License-Identifier: Apache-2.0
// *******************************************************************************
/**
 * @name Extracted compilations
 * @description The compilations stored in the database: their compilers and
 *              source files. The tracer starts the extractor as
 *              `extractor --mimic <compiler> <arguments>`.
 * @kind table
 * @id score/cpp/extracted-compilations
 */

import cpp

/** Holds if `c` was extracted while mimicking `compiler`. */
predicate mimics(Compilation c, string compiler) {
  c.getArgument(1) = "--mimic" and c.getArgument(2) = compiler
}

/** Each compiler with its number of compilations. */
query predicate compilers(string compiler, int compilations) {
  compilations = strictcount(Compilation c | mimics(c, compiler))
}

/**
 * The main source file of each compilation, with the messages of the
 * error-level diagnostics from its extraction, or a note that the extractor
 * terminated abnormally without one. A normally terminated extractor can still
 * emit errors and produce an incomplete database.
 */
query predicate compiledFiles(string path, string abortedBy) {
  exists(Compilation c, string errors |
    (
      path = c.getAFileCompiled().getAbsolutePath() or
      not exists(File f | f = c.getAFileCompiled()) and path = "<unknown source>"
    ) and
    errors = concat(Diagnostic d | d.getCompilation() = c and d.getSeverity() >= 3 | d.getMessage(), "; ")
  |
    if errors != "" then abortedBy = errors
    else if exists(Diagnostic d | d.getCompilation() = c and d.getSeverity() >= 3)
    then abortedBy = "the extractor reported an error without a message"
    else if not c.normalTermination()
    then abortedBy = "the extractor terminated abnormally"
    else abortedBy = ""
  )
}
