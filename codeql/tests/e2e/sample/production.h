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
#ifndef SAMPLE_PRODUCTION_H
#define SAMPLE_PRODUCTION_H

#include <cstdint>

namespace sample
{

// Finding: RULE-12-3-1, cpp/misra/union-keyword-used.
union Register
{
    // No finding: RULE-0-2-1, cpp/misra/unused-limited-visibility-variable,
    // reports both members as unused, as it does in status.h, but the
    // deviation record in coding-standards.yml removes these findings in
    // this file.
    std::uint32_t value;
    float as_float;
};

std::int32_t Clamp(std::int32_t value, std::int32_t limit);

}  // namespace sample

#endif  // SAMPLE_PRODUCTION_H
