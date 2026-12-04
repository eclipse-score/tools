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
// Test code: its findings are reported only when testonly targets are analysed.
#include "production.h"

namespace sample
{

// Finding: RULE-6-5-1, cpp/misra/external-linkage-not-declared-in-header-file-misra.
std::int32_t ClampForTest(std::int32_t value)
{
    if (value > 10)
    {
        // Finding: RULE-9-6-1, cpp/misra/goto-statement-should-not-be-used.
        goto clamp;
    }
    return value;
clamp:
    return 10;
}

}  // namespace sample
