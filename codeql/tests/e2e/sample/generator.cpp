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
// A build tool: the build runs it to generate limit.h. Not product code, so it
// is not analysed.
#include <iostream>

int main()
{
    std::cout << "#include <cstdint>\nconstexpr std::int32_t kLimit{10};\n";
    return 0;
}
