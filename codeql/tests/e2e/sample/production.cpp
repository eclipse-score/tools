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
#include "production.h"

#include "status.h"

// SSE headers are only available on x86. Clang 22 uses __builtin_elementwise_sqrt
// in them, and even their unused inline functions must be extracted without errors.
#if defined(__x86_64__)
#include <emmintrin.h>
#endif

namespace sample
{

std::int32_t Clamp(std::int32_t value, std::int32_t limit)
{
    if (value > limit)
    {
        // Finding: RULE-9-6-1, cpp/misra/goto-statement-should-not-be-used.
        goto clamp;
    }
    return value;
clamp:
    return limit;
}

}  // namespace sample
