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

#ifndef SAMPLE_STATUS_H
#define SAMPLE_STATUS_H

#include <cstdint>

namespace sample
{

// The same union as Register in production.h, but outside the scope of the
// deviation record in coding-standards.yml.
// Finding: RULE-12-3-1, cpp/misra/union-keyword-used.
union Status
{
    // Finding: RULE-0-2-1, cpp/misra/unused-limited-visibility-variable.
    std::uint32_t code;
    // Finding: RULE-0-2-1, cpp/misra/unused-limited-visibility-variable.
    float ratio;
};

}  // namespace sample

#endif  // SAMPLE_STATUS_H
