/********************************************************************************
 * Copyright (c) 2026 Contributors to the Eclipse Foundation
 *
 * See the NOTICE file(s) distributed with this work for additional
 * information regarding copyright ownership.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Apache License Version 2.0 which is available at
 * https://www.apache.org/licenses/LICENSE-2.0
 *
 * SPDX-License-Identifier: Apache-2.0
 ********************************************************************************/
// Has a problem that one of CodeQL's own security queries reports.
#include <cstdio>

namespace sample
{

void PrintLimit(const char* limit)
{
    // Finding: cpp/wrong-number-format-arguments, the second %s is missing its argument.
    static_cast<void>(std::printf("limit: %s (%s)\n", limit));
}

}  // namespace sample
