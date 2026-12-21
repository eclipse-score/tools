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

// CodeQL 2.23.9 treats __builtin_elementwise_sqrt as returning void, whereas
// Clang 22 uses it in xmmintrin.h and emmintrin.h with scalar and vector floating
// point arguments. Its return type is the argument type. Declare the builtin
// for the extractor so it can type-check these SSE intrinsics.
// Remove this preinclude when upgrading to a CodeQL version with builtin support.
#if defined(__clang__) && __clang_major__ >= 22 && (defined(__x86_64__) || defined(__i386__))
#ifdef __cplusplus
template <class T> T __builtin_elementwise_sqrt(T);
#else
typedef float __codeql_float4 __attribute__((vector_size(16)));
typedef double __codeql_double2 __attribute__((vector_size(16)));
float __builtin_elementwise_sqrt(float) __attribute__((overloadable));
double __builtin_elementwise_sqrt(double) __attribute__((overloadable));
__codeql_float4 __builtin_elementwise_sqrt(__codeql_float4) __attribute__((overloadable));
__codeql_double2 __builtin_elementwise_sqrt(__codeql_double2) __attribute__((overloadable));
#endif
#endif
