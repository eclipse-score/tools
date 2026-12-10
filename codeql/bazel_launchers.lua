-- *******************************************************************************
-- Copyright (c) 2026 Contributors to the Eclipse Foundation
--
-- See the NOTICE file(s) distributed with this work for additional
-- information regarding copyright ownership.
--
-- This program and the accompanying materials are made available under the
-- terms of the Apache License Version 2.0 which is available at
-- https://www.apache.org/licenses/LICENSE-2.0
--
-- SPDX-License-Identifier: Apache-2.0
-- *******************************************************************************

-- Extra CodeQL tracer configuration (`codeql database init --extra-tracing-config`):
-- extracts the compilations of Bazel actions from Bazel's action launchers, and
-- corrects CodeQL's handling of the QNX compiler drivers (qnxMatcher).
--
-- CodeQL's tracer is an LD_PRELOAD library. It recognises a compiler only from
-- inside the compiler's own process, so it never sees a statically linked
-- compiler such as the S-CORE GCC. Bazel starts every local action through a
-- dynamically linked launcher, though, and the launcher's command line holds
-- the action's command:
--
--   linux-sandbox   <options, e.g. -W <working dir>> -- <command>
--   process-wrapper <options, e.g. --timeout=0> <command>   (in the working directory)
--
-- For a compiler command, the matcher below runs the C/C++ extractor on it from
-- the launcher, after the action. Tracing continues below the launcher, so
-- CodeQL's own matchers still extract a dynamically linked compiler, also one
-- behind a wrapper script, from inside its process. The extractor then records
-- the compilation for the whole process chain, and the launcher's extractor
-- exits without extracting it a second time. Only a statically linked compiler,
-- which the tracer cannot see, is extracted from the launcher.
--
-- The API is described in tools/tracer/base.lua of the CodeQL bundle;
-- GetRegisteredMatchers needs CodeQL 2.16.0 or newer. The tracer's Lua has no
-- io library, so the matcher works on names and arguments only.
--
-- Lua for Python readers:
--   local x = ...          a variable of this file or function (without `local`: global)
--   nil, ~=, ..            None, !=, string concatenation
--   {'a', 'b'}             a list; indices start at 1, #t is its length
--   {key = value}          a dict; t.key and t['key'] are the same lookup, a
--                          missing key gives nil
--   for i, v in ipairs(t)  for i, v in enumerate(t, start=1)
--   s:sub(i, j)            s[i-1:j], i.e. characters i to j, both included
--   s:match(pattern)       like re.search; `%` escapes instead of `\`, and a
--                          pattern with (...) returns the captured part
--   return a, b            returns two values, like a Python tuple

-- Tells the tracer which version of its configuration API this file is
-- written for. The tracer refuses to load the file without it.
function GetCompatibleVersions() return {'1.0.0'} end

-- The launchers through which Bazel starts local actions, as a set.
local LAUNCHERS = {['linux-sandbox'] = true, ['process-wrapper'] = true}

-- The name patterns of CodeQL's own C/C++ tracer configuration for Linux:
-- any name that contains `clang`, `cc` or `++`. `%+` is a literal `+`.
local COMPILER_PATTERNS = {'^.*clang.*$', '^.*cc.*$', '^.*%+%+.*$'}

-- Returns the file name of a path, like os.path.basename.
--
-- The pattern captures the characters after the last `/`; a path without `/`
-- is returned unchanged.
local function basename(path) return path:match('([^/]+)$') or path end

-- Decides whether the action's command is a compiler that this file has to
-- extract: true if its file name matches CodeQL's compiler patterns.
--
-- QNX qcc/q++ are dynamically linked: qnxMatcher below handles them inside the
-- action. They are therefore left out.
local function isCompiler(command)
    local name = basename(command)
    if name == 'qcc' or name == 'q++' then return false end
    for _, pattern in ipairs(COMPILER_PATTERNS) do
        if name:match(pattern) then return true end
    end
    return false
end

-- Finds the action's command in a launcher's command line.
--
-- Returns two values: the index of the command in argv, and the action's
-- working directory from `-W <dir>` (nil: the launcher's own working directory,
-- as for process-wrapper). Returns nil, nil if there is no command.
--
-- Bazel builds both command lines the same way in all releases from 8.6 to 9.3:
--   linux-sandbox:   options, among them `-W <dir>`, then `--`, then the
--                    command. The command is the argument after `--`.
--   process-wrapper: options, all in the form `--name=value`, then the
--                    command. The command is the first argument without a
--                    leading `-`.
local function actionCommand(launcher, argv)
    local workingDirectory = nil
    for i, arg in ipairs(argv) do
        if arg == '--' then return i + 1, workingDirectory end
        if launcher == 'linux-sandbox' then
            -- Remembers the value of `-W`, the argument after it.
            if arg == '-W' then workingDirectory = argv[i + 1] end
        elseif arg:sub(1, 1) ~= '-' then
            return i, workingDirectory
        end
    end
    return nil, nil
end

-- The matcher: the tracer calls it for every program that a traced process
-- starts, before the program runs, with the program's file name, its path,
-- its arguments (`launcherArguments.argv`, without the program itself) and the
-- language ('cpp'). Returning nil means "not mine": the tracer asks the next
-- matcher. Returning a table tells the tracer what to do:
--   trace = true         keep tracing the program and the processes it starts,
--                        so CodeQL's own matchers still see a dynamically
--                        linked compiler inside the action.
--   order = ORDER_AFTER  run `invocation` after the program has finished.
--   invocation           the program to run: path and arguments.
--
-- For a launcher whose action is a compiler, it runs CodeQL's C/C++ extractor
-- with the action's compiler command, after the action:
--
--   /bin/sh -c 'cd "$1" && shift && exec "$@"' sh <working dir> \
--       <extractor> --mimic <compiler> <compiler arguments>
--
-- The shell changes to the action's working directory, since the compiler
-- path and the file paths of the action are relative to it, and then replaces
-- itself with the extractor. `--mimic` makes the extractor ask the compiler for
-- its include paths and macros and then parse the sources like it.
local function launcherMatcher(launcher, _launcherPath, launcherArguments, languageId)
    if not LAUNCHERS[launcher] then return nil end
    local argv = launcherArguments.argv
    local commandIndex, workingDirectory = actionCommand(launcher, argv)
    -- argv[commandIndex] is nil if `--` is the last argument.
    if commandIndex == nil or argv[commandIndex] == nil then return nil end
    local compiler = argv[commandIndex]
    if not isCompiler(compiler) then return nil end
    Log(1, 'Bazel action through %s with compiler %s', launcher, compiler)

    local extractor = AbsolutifyExtractorPath(languageId, GetPlatformToolsDirectory() .. 'extractor')
    local shellArgv = {
        '-c', 'cd "$1" && shift && exec "$@"', 'sh', workingDirectory or '.',
        extractor, '--mimic', compiler,
    }
    -- Appends the compiler's arguments, everything after the command.
    for i = commandIndex + 1, #argv do table.insert(shellArgv, argv[i]) end
    return {
        trace = true,
        order = ORDER_AFTER,
        invocation = {path = '/bin/sh', arguments = {argv = shellArgv}},
    }
end

-- The QNX compiler drivers. `%+` is a literal `+`.
local QNX_DRIVERS = {'^qcc$', '^q%+%+$'}

-- The options that qnxMatcher adds to a QNX compiler command:
--   -nopipe    qcc and q++ pipe the output of the compiler proper (cc1,
--              cc1plus) into the assembler by default. CodeQL extracts a
--              compilation from the cc1/cc1plus process and skips one that
--              writes to a pipe ("a gcc cc1 call that writes to stdout").
--   -D_LIBCPP_USE_IS_CONVERTIBLE_FALLBACK
--              QNX's libc++ checks for the compiler builtin __is_convertible_to
--              and then uses __is_convertible. GCC 12 has neither, so libc++
--              uses its portable implementation. CodeQL's C++ front end,
--              imitating GCC 12, has __is_convertible_to but not
--              __is_convertible, so code that uses std::is_convertible, e.g.
--              through <chrono> or <atomic>, gets extraction errors. The macro
--              selects the portable implementation, as with the real compiler.
--              https://github.com/github/codeql/issues/23094
local QNX_OPTIONS = {'-nopipe', '-D_LIBCPP_USE_IS_CONVERTIBLE_FALLBACK'}

-- Whether a compiler driver's arguments compile (`-c`) rather than link.
local function isCompilation(argv)
    for _, arg in ipairs(argv) do
        if arg == '-c' then return true end
    end
    return false
end

-- Makes CodeQL extract the compilations of the QNX compiler drivers qcc and q++.
--
-- CodeQL's own configuration has a matcher for them that adds -nopipe, but its
-- pattern for q++, '^q++$', does not match "q++": in a Lua pattern, `+` repeats
-- the character before it, so the pattern means "one or more q, then +". Bazel
-- compiles C++ with q++, so without this matcher CodeQL extracts these
-- compilations only from q++ itself. That extraction fails: it cannot ask q++
-- for its include paths and misses the system headers and the `-isystem`
-- directories ("cannot open source file").
-- https://github.com/github/codeql/issues/23440
-- qcc is matched as well, since it also compiles C++ and then needs the libc++
-- macro of QNX_OPTIONS.
--
-- For a compilation (`-c`), the matcher replaces the driver process with the
-- same driver and the options of QNX_OPTIONS before its arguments
-- (ORDER_REPLACE). BuildExtractorInvocation builds that invocation: with the
-- driver as "extractor" and the options as `prepend`. Tracing continues
-- (trace = true), so CodeQL's own matchers for cc1 and cc1plus extract the
-- compilation.
--
-- Any other call, e.g. a link, runs unchanged: the matcher only keeps CodeQL's
-- own matcher for qcc from replacing it. The tracer names the driver after its
-- resolved path, and in the QNX SDP from qnx.com q++ is a symbolic link to
-- qcc. The replacement therefore starts qcc, which compiles a C++ source file
-- like q++, but links without the C++ standard library.
local function qnxMatcher(compilerName, compilerPath, compilerArguments, languageId)
    for _, pattern in ipairs(QNX_DRIVERS) do
        if compilerName:match(pattern) and isCompilation(compilerArguments.argv) then
            return {
                trace = true,
                order = ORDER_REPLACE,
                invocation = BuildExtractorInvocation(
                    languageId, compilerPath, compilerPath, compilerArguments, QNX_OPTIONS, nil),
            }
        elseif compilerName:match(pattern) then
            return {trace = true}
        end
    end
    return nil
end

-- Registers the matchers for C/C++: the tracer calls it once, after loading
-- CodeQL's own configuration, and uses the returned matchers instead of
-- CodeQL's. The list therefore starts with launcherMatcher and qnxMatcher and
-- then holds CodeQL's own matchers, unchanged, in their order. The tracer stops
-- at the first matcher that does not return nil.
function RegisterExtraConfig()
    local matchers = {launcherMatcher, qnxMatcher}
    for _, matcher in ipairs(GetRegisteredMatchers('cpp')) do table.insert(matchers, matcher) end
    return {cpp = matchers}
end
