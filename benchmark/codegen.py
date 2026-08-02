"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.


Render C++, CMake, initialization data, and manifests from a benchmark execution plan.
"""

from __future__ import annotations

import json
import random
import struct
from pathlib import Path
from typing import Any

from .cases import (
    ALIGNMENT,
    DTYPE_BYTES,
    FieldValue,
    StructValue,
    cpp_identifier,
    dtype_field,
    integer_field,
    struct_expression,
)
from .plan import KernelBatch, PlannedCase, PlannedParameter


COPYRIGHT = """/**
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.
*/
"""
WARMUP_COUNT = 5
SAMPLE_COUNT = 20
GENERATOR_VERSION = 3

def call_template_arguments(case: PlannedCase) -> list[str]:
    declared = case.overload.get("call_template_arguments")
    if declared is None:
        return [value.cpp for value in case.template_values.values()]
    result = []
    for item in declared:
        if item["kind"] == "parameter_type":
            cpp_type = case.parameters[item["parameter"]].cpp_type
            assert cpp_type is not None
            result.append(cpp_type)
        else:
            result.append(case.template_values[item["parameter"]].cpp)
    return result


def initialized_tile_resources(case: PlannedCase) -> list[PlannedParameter]:
    result: list[PlannedParameter] = []
    seen: set[str] = set()
    for name in case.parameter_order:
        parameter = case.parameters[name]
        if (
            parameter.tile_type is None
            or parameter.resource_id is None
            or parameter.init is None
            or parameter.init_gm_offset is None
            or parameter.resource_id in seen
        ):
            continue
        result.append(parameter)
        seen.add(parameter.resource_id)
    return result


def render_using(alias: str, cpp_type: str, indent: str = "    ") -> list[str]:
    single_line = f"{indent}using {alias} = {cpp_type};"
    if len(single_line) <= 120 or "<" not in cpp_type:
        return [single_line]
    prefix, arguments_text = cpp_type.split("<", 1)
    arguments_text = arguments_text[:-1]
    arguments: list[str] = []
    current = []
    depth = 0
    for character in arguments_text:
        if character == "<":
            depth += 1
        elif character == ">":
            depth -= 1
        if character == "," and depth == 0:
            arguments.append("".join(current).strip())
            current = []
        else:
            current.append(character)
    arguments.append("".join(current).strip())
    lines = [f"{indent}using {alias} = {prefix}<"]
    for index, argument in enumerate(arguments):
        suffix = "," if index + 1 < len(arguments) else ">;"
        lines.append(f"{indent}    {argument}{suffix}")
    return lines


def render_case_setup(case: PlannedCase) -> list[str]:
    lines = []
    for parameter in initialized_tile_resources(case):
        lines.append(f"        TLOAD({parameter.cpp_expr}, case{case.case_index}{cpp_identifier(parameter.name)}Init);")
    if lines:
        lines.append("        pipe_barrier(PIPE_ALL);")
    return lines


def render_case(case: PlannedCase) -> str:
    lines = [
        f"AICORE void RunCase{case.case_index}(__gm__ uint8_t* workspace, __gm__ uint64_t* ticks)",
        "{",
    ]
    for name in case.parameter_order:
        parameter = case.parameters[name]
        if parameter.struct is None or parameter.cpp_type is None:
            continue
        lines.extend(render_using(parameter.cpp_type, parameter.struct.cpp_type))
        constructor_args = list(parameter.struct.constructor_args)
        if parameter.type_ref == "pto::GlobalTensor":
            assert parameter.gm_offset is not None
            dtype = dtype_field(parameter.struct, case.source, name)
            shape = parameter.struct.fields["shape"]
            stride = parameter.struct.fields["stride"]
            assert isinstance(shape, StructValue) and isinstance(stride, StructValue)
            constructor_args = [
                f"reinterpret_cast<__gm__ {dtype}*>(workspace + {parameter.gm_offset})",
                struct_expression(shape),
                struct_expression(stride),
            ]
        if constructor_args:
            lines.append(f"    {parameter.cpp_type} {parameter.cpp_expr}({', '.join(constructor_args)});")
        else:
            lines.append(f"    {parameter.cpp_type} {parameter.cpp_expr};")
        if parameter.tile_address is not None:
            lines.append(f"    TASSIGN<{parameter.tile_address}>({parameter.cpp_expr});")
    for parameter in initialized_tile_resources(case):
        assert parameter.struct is not None and parameter.init_gm_offset is not None
        dtype = dtype_field(parameter.struct, case.source, parameter.name)
        rows = integer_field(parameter.struct, "rows", case.source, parameter.name)
        cols = integer_field(parameter.struct, "cols", case.source, parameter.name)
        prefix = f"Case{case.case_index}{cpp_identifier(parameter.name)}Init"
        lines.extend(render_using(f"{prefix}Shape", f"pto::Shape<1, 1, 1, {rows}, {cols}>"))
        lines.extend(
            render_using(
                f"{prefix}Stride", f"pto::Stride<{rows * cols}, {rows * cols}, {rows * cols}, {cols}, 1>"
            )
        )
        lines.extend(render_using(f"{prefix}Type", f"pto::GlobalTensor<{dtype}, {prefix}Shape, {prefix}Stride>"))
        lines.extend(
            [
                f"    {prefix}Type case{case.case_index}{cpp_identifier(parameter.name)}Init(",
                f"        reinterpret_cast<__gm__ {dtype}*>(workspace + {parameter.init_gm_offset}),",
                f"        {prefix}Shape(), {prefix}Stride());",
            ]
        )
    arguments = [
        case.parameters[name].cpp_expr
        for name in case.parameter_order
        if not case.parameters[name].omit_from_call
    ]
    template_arguments = call_template_arguments(case)
    template_suffix = f"<{', '.join(template_arguments)}>" if template_arguments else ""
    namespace_prefix = "" if case.namespace == "pto" else f"{case.namespace}::"
    call = f"{namespace_prefix}{case.api}{template_suffix}({', '.join(arguments)});"
    setup = render_case_setup(case)
    if setup and not case.measurement["reset_before_each"]:
        lines.extend(item.replace("        ", "    ", 1) for item in setup)
    lines.append(f"    for (int iteration = 0; iteration < {WARMUP_COUNT}; ++iteration) {{")
    if case.measurement["reset_before_each"]:
        lines.extend(setup)
    lines.extend([f"        {call}", "        pipe_barrier(PIPE_ALL);", "    }"])
    lines.append(f"    for (int sample = 0; sample < {SAMPLE_COUNT}; ++sample) {{")
    if case.measurement["reset_before_each"]:
        lines.extend(setup)
    if not (case.measurement["reset_before_each"] and setup):
        lines.append("        pipe_barrier(PIPE_ALL);")
    lines.extend(
        [
            "        const uint64_t begin = ReadSysCnt();",
            f"        {call}",
            "        pipe_barrier(PIPE_ALL);",
            "        const uint64_t end = ReadSysCnt();",
            "        ticks[sample] = end - begin;",
            "    }",
            "}",
        ]
    )
    return "\n".join(lines)


def render_kernel(batch: KernelBatch) -> str:
    run_cases = "\n\n".join(render_case(case) for case in batch.cases)
    calls = "\n".join(
        f"    RunCase{case.case_index}(workspace, ticks + {index * SAMPLE_COUNT});"
        for index, case in enumerate(batch.cases)
    )
    suffix = batch.symbol_suffix
    return f"""{COPYRIGHT}
#include <cstdint>

#include <pto/pto-inst.hpp>

using namespace pto;

inline AICORE uint64_t ReadSysCnt()
{{
    uint64_t value;
    asm volatile("MOV %0, SYS_CNT\\n" : "+l"(value));
    return value;
}}

{run_cases}

extern "C" __global__ AICORE void Benchmark{suffix}(__gm__ uint8_t* workspace, __gm__ uint64_t* ticks)
{{
{calls}
}}

void LaunchBenchmark{suffix}(uint8_t* workspace, uint64_t* ticks, void* stream)
{{
    Benchmark{suffix}<<<1, nullptr, stream>>>(workspace, ticks);
}}
"""


def initialization_values(init: dict[str, Any], count: int, dtype: str) -> list[int | float | bool]:
    kind = init["kind"]
    rng = random.Random(init.get("seed", 0))
    is_float = dtype in {"float", "half", "bfloat16_t"}
    if kind == "constant":
        return [init["value"]] * count
    if kind == "sequence":
        return [init["start"] + index * init["step"] for index in range(count)]
    if kind == "indices":
        return [rng.randrange(init["upper_bound"]) for _ in range(count)]
    if kind == "mask":
        return [1 if rng.random() < init["probability"] else 0 for _ in range(count)]
    lower, upper = init["range"]
    if is_float:
        return [rng.uniform(lower, upper) for _ in range(count)]
    return [rng.randint(math.ceil(lower), math.floor(upper)) for _ in range(count)]


def pack_initialization(dtype: str, values: list[int | float | bool]) -> bytes:
    formats = {
        "bool": "?",
        "int8_t": "b",
        "uint8_t": "B",
        "int16_t": "h",
        "uint16_t": "H",
        "int32_t": "i",
        "uint32_t": "I",
        "int64_t": "q",
        "uint64_t": "Q",
        "float": "f",
        "half": "e",
    }
    if dtype == "bfloat16_t":
        result = bytearray()
        for value in values:
            bits = struct.unpack("<I", struct.pack("<f", float(value)))[0]
            result.extend(struct.pack("<H", bits >> 16))
        return bytes(result)
    if dtype == "pto::int4b_t":
        return bytes(int(value) & 0x0F for value in values)
    if dtype not in formats:
        raise ValueError(f"unsupported initialization dtype {dtype}")
    return struct.pack("<" + formats[dtype] * len(values), *values)


def make_initialization_blob(batch: KernelBatch) -> bytes:
    blob = bytearray(batch.workspace_size)
    initialized: set[tuple[str, str]] = set()
    for case in batch.cases:
        for parameter in case.parameters.values():
            if parameter.init is None or parameter.struct is None or parameter.resource_id is None:
                continue
            key = (f"case{case.case_index}", parameter.resource_id)
            if key in initialized:
                continue
            initialized.add(key)
            dtype = dtype_field(parameter.struct, case.source, parameter.name)
            if parameter.tile_type is not None:
                assert parameter.init_gm_offset is not None
                offset = parameter.init_gm_offset
                size = parameter.tile_bytes
            elif parameter.type_ref == "pto::GlobalTensor":
                assert parameter.gm_offset is not None
                offset = parameter.gm_offset
                size = parameter.gm_bytes
            else:
                continue
            count = size // DTYPE_BYTES[dtype]
            try:
                payload = pack_initialization(dtype, initialization_values(parameter.init, count, dtype))
            except (OverflowError, struct.error, ValueError) as error:
                raise GenerationError(
                    case.source,
                    f"$.cases[{case.source_case_index}].args.{parameter.name}.init",
                    str(error),
                ) from error
            blob[offset : offset + len(payload)] = payload
    return bytes(blob)


def cpp_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=True)


def render_main(
    batches: list[KernelBatch],
    cases: list[PlannedCase],
    schema_hash: str,
    provenance: dict[str, Any],
    generator_hash: str,
    case_set_hash: str,
) -> str:
    case_count = len(cases)
    declarations = "\n".join(
        f"void LaunchBenchmark{batch.symbol_suffix}(uint8_t* workspace, uint64_t* ticks, void* stream);"
        for batch in batches
    )
    launches = []
    tick_offset = 0
    for batch in batches:
        launches.extend(
            [
                f"    LoadWorkspace({cpp_string(batch.stem + '_init.bin')}, workspaceDevice, {batch.workspace_size});",
                f"    LaunchBenchmark{batch.symbol_suffix}(workspaceDevice, ticksDevice + {tick_offset}, stream);",
                "    CheckAcl(aclrtSynchronizeStream(stream), \"aclrtSynchronizeStream batch\");",
            ]
        )
        tick_offset += len(batch.cases) * SAMPLE_COUNT
    launch_text = "\n".join(launches)
    workspace_size = max((batch.workspace_size for batch in batches), default=ALIGNMENT)
    case_rows = []
    for case in cases:
        case_rows.append(
            "\n".join(
                [
                    "    {",
                    f"        {cpp_string(case.case_id)},",
                    f"        {cpp_string(case.case_name)},",
                    f"        {cpp_string(case.signature_id)},",
                    f"        {cpp_string(case.api)},",
                    "    },",
                ]
            )
        )
    case_table = "\n".join(case_rows)
    return rf"""{COPYRIGHT}
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <acl/acl.h>

{declarations}

namespace {{
struct CaseInfo {{
    const char* id;
    const char* name;
    const char* signature;
    const char* api;
}};

constexpr CaseInfo kCases[] = {{
{case_table}
}};

void CheckAcl(aclError status, const char* operation)
{{
    if (status != ACL_SUCCESS) {{
        throw std::runtime_error(std::string(operation) + " failed with ACL error " + std::to_string(status));
    }}
}}

std::string JsonEscape(const std::string& value)
{{
    std::string result;
    for (char character : value) {{
        switch (character) {{
            case '\\': result += "\\\\"; break;
            case '"': result += "\\\""; break;
            case '\b': result += "\\b"; break;
            case '\f': result += "\\f"; break;
            case '\n': result += "\\n"; break;
            case '\r': result += "\\r"; break;
            case '\t': result += "\\t"; break;
            default: {{
                const auto byte = static_cast<unsigned char>(character);
                if (byte < 0x20) {{
                    constexpr char kHex[] = "0123456789abcdef";
                    result += "\\u00";
                    result.push_back(kHex[byte >> 4]);
                    result.push_back(kHex[byte & 0x0f]);
                }} else {{
                    result.push_back(character);
                }}
            }}
        }}
    }}
    return result;
}}

void LoadWorkspace(const std::string& filename, uint8_t* device, std::size_t expectedSize)
{{
    std::ifstream input(std::string(PTO_BENCHMARK_DATA_DIR) + "/" + filename, std::ios::binary);
    if (!input) {{
        throw std::runtime_error("cannot open initialization file " + filename);
    }}
    std::vector<uint8_t> data(expectedSize);
    input.read(reinterpret_cast<char*>(data.data()), static_cast<std::streamsize>(data.size()));
    if (input.gcount() != static_cast<std::streamsize>(data.size())) {{
        throw std::runtime_error("initialization file has an unexpected size: " + filename);
    }}
    CheckAcl(
        aclrtMemcpy(device, expectedSize, data.data(), expectedSize, ACL_MEMCPY_HOST_TO_DEVICE),
        "aclrtMemcpy host-to-device");
}}

std::string Option(int argc, char** argv, const std::string& name, const std::string& fallback)
{{
    for (int index = 1; index + 1 < argc; ++index) {{
        if (argv[index] == name) {{
            return argv[index + 1];
        }}
    }}
    return fallback;
}}
}} // namespace

int main(int argc, char** argv)
{{
    constexpr std::size_t kWorkspaceSize = {workspace_size};
    constexpr std::size_t kTickCount = {case_count * SAMPLE_COUNT};
    const int deviceId = std::stoi(Option(argc, argv, "--device-id", "0"));
    const std::string outputPath = Option(argc, argv, "--output", "-");
    const std::string soc = Option(argc, argv, "--soc", "unknown");
    const std::string runMode = Option(argc, argv, "--run-mode", "unknown");
    const std::string cannVersion = Option(argc, argv, "--cann-version", "unknown");
    const std::string compilerVersion = Option(argc, argv, "--compiler-version", "unknown");
    const std::string driverVersion = Option(argc, argv, "--driver-version", "unknown");
    const std::string sysCntHz = Option(argc, argv, "--sys-cnt-hz", "");
    std::string sysCntHzJson = "null";
    if (!sysCntHz.empty()) {{
        std::size_t parsed = 0;
        const double frequency = std::stod(sysCntHz, &parsed);
        if (parsed != sysCntHz.size() || !std::isfinite(frequency) || frequency <= 0) {{
            throw std::invalid_argument("--sys-cnt-hz must be a positive number");
        }}
        std::ostringstream frequencyJson;
        frequencyJson << std::setprecision(17) << frequency;
        sysCntHzJson = frequencyJson.str();
    }}
    CheckAcl(aclInit(nullptr), "aclInit");
    CheckAcl(aclrtSetDevice(deviceId), "aclrtSetDevice");
    aclrtStream stream = nullptr;
    CheckAcl(aclrtCreateStream(&stream), "aclrtCreateStream");
    uint8_t* workspaceDevice = nullptr;
    uint64_t* ticksDevice = nullptr;
    CheckAcl(
        aclrtMalloc(reinterpret_cast<void**>(&workspaceDevice), kWorkspaceSize, ACL_MEM_MALLOC_HUGE_FIRST),
        "aclrtMalloc workspace");
    CheckAcl(
        aclrtMalloc(reinterpret_cast<void**>(&ticksDevice), kTickCount * sizeof(uint64_t), ACL_MEM_MALLOC_HUGE_FIRST),
        "aclrtMalloc ticks");
{launch_text}
    CheckAcl(aclrtSynchronizeStream(stream), "aclrtSynchronizeStream");
    std::vector<uint64_t> ticks(kTickCount);
    CheckAcl(
        aclrtMemcpy(
            ticks.data(), ticks.size() * sizeof(uint64_t), ticksDevice, ticks.size() * sizeof(uint64_t),
            ACL_MEMCPY_DEVICE_TO_HOST),
        "aclrtMemcpy device-to-host");
    std::ofstream file;
    std::ostream* output = &std::cout;
    if (outputPath != "-") {{
        file.open(outputPath);
        if (!file) {{
            throw std::runtime_error("cannot open result file " + outputPath);
        }}
        output = &file;
    }}
    *output << "{{\"record_type\":\"session\",\"format_version\":1"
            << ",\"soc\":\"" << JsonEscape(soc) << "\""
            << ",\"run_mode\":\"" << JsonEscape(runMode) << "\""
            << ",\"device_id\":" << deviceId
            << ",\"pto_revision\":\"{provenance['pto_revision']}\""
            << ",\"pto_dirty\":{str(provenance['pto_dirty']).lower()}"
            << ",\"source_state_sha256\":\"{provenance['source_state_sha256']}\""
            << ",\"catalog_sha256\":\"{schema_hash}\""
            << ",\"case_set_sha256\":\"{case_set_hash}\""
            << ",\"generator_sha256\":\"{generator_hash}\""
            << ",\"generator_version\":{GENERATOR_VERSION}"
            << ",\"cann_version\":\"" << JsonEscape(cannVersion) << "\""
            << ",\"compiler_version\":\"" << JsonEscape(compilerVersion) << "\""
            << ",\"driver_version\":\"" << JsonEscape(driverVersion) << "\""
            << ",\"warmup_count\":{WARMUP_COUNT},\"sample_count\":{SAMPLE_COUNT}"
            << ",\"sys_cnt_hz\":" << sysCntHzJson << "}}\n";
    for (std::size_t caseIndex = 0; caseIndex < {case_count}; ++caseIndex) {{
        for (std::size_t sample = 0; sample < {SAMPLE_COUNT}; ++sample) {{
            const uint64_t value = ticks[caseIndex * {SAMPLE_COUNT} + sample];
            *output << "{{\"record_type\":\"sample\",\"case_id\":\"" << kCases[caseIndex].id
                    << "\",\"case_name\":\"" << JsonEscape(kCases[caseIndex].name)
                    << "\",\"signature_id\":\"" << kCases[caseIndex].signature
                    << "\",\"api\":\"" << kCases[caseIndex].api << "\",\"sample_index\":" << sample
                    << ",\"sys_cnt_ticks\":" << value << "}}\n";
        }}
    }}
    CheckAcl(aclrtFree(ticksDevice), "aclrtFree ticks");
    CheckAcl(aclrtFree(workspaceDevice), "aclrtFree workspace");
    CheckAcl(aclrtDestroyStream(stream), "aclrtDestroyStream");
    CheckAcl(aclrtResetDevice(deviceId), "aclrtResetDevice");
    CheckAcl(aclFinalize(), "aclFinalize");
    return 0;
}}
"""


def render_cmake(batches: list[KernelBatch]) -> str:
    targets = []
    for batch in batches:
        cce_arch = "dav-c220" if batch.architecture == "mix" else f"dav-c220-{batch.architecture}"
        targets.append(
            f"""add_library({batch.stem} SHARED {batch.stem}.cpp)
target_compile_options({batch.stem} PRIVATE ${{CMAKE_CCE_COMPILE_OPTIONS}}
    --cce-aicore-arch={cce_arch} -DMEMORY_BASE -std=c++17)
target_include_directories({batch.stem} PRIVATE
    ${{PTO_ISA_ROOT}}/include
    ${{ASCEND_HOME_PATH}}/pkg_inc
    ${{ASCEND_HOME_PATH}}/pkg_inc/profiling
    ${{ASCEND_HOME_PATH}}/pkg_inc/runtime/runtime)
target_link_options({batch.stem} PRIVATE --cce-fatobj-link)"""
        )
    target_text = "\n\n".join(targets)
    libraries = " ".join(batch.stem for batch in batches)
    return f"""# Copyright (c) 2025 Huawei Technologies Co., Ltd.
cmake_minimum_required(VERSION 3.16)
project(pto_generated_benchmark)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(PTO_ISA_ROOT "${{CMAKE_CURRENT_LIST_DIR}}/../../../.." CACHE PATH "PTO-ISA source tree")
set(ASCEND_HOME_PATH "$ENV{{ASCEND_HOME_PATH}}")

set(CMAKE_CCE_COMPILE_OPTIONS
    -xcce -Xhost-start -Xhost-end
    "SHELL:-mllvm -cce-aicore-stack-size=0x8000"
    "SHELL:-mllvm -cce-aicore-function-stack-size=0x8000"
    "SHELL:-mllvm -cce-aicore-record-overflow=true"
    "SHELL:-mllvm -cce-aicore-addr-transform")

{target_text}

add_executable(run_benchmark main.cpp)
target_compile_options(run_benchmark PRIVATE -xc++ "SHELL:-include stdint.h" "SHELL:-include stddef.h")
target_compile_definitions(run_benchmark PRIVATE PTO_BENCHMARK_DATA_DIR=\\\"${{CMAKE_CURRENT_LIST_DIR}}\\\")
target_include_directories(run_benchmark PRIVATE ${{ASCEND_HOME_PATH}}/include)
target_link_directories(run_benchmark PUBLIC
    ${{ASCEND_HOME_PATH}}/lib64
    ${{ASCEND_HOME_PATH}}/simulator/${{SOC_VERSION}}/lib
    ${{ASCEND_HOME_PATH}}/tools/simulator/${{SOC_VERSION}}/lib)
target_link_libraries(run_benchmark PRIVATE {libraries}
    $<BUILD_INTERFACE:$<$<STREQUAL:${{RUN_MODE}},sim>:runtime_camodel>>
    $<BUILD_INTERFACE:$<$<STREQUAL:${{RUN_MODE}},npu>:runtime>>
    stdc++ ascendcl m tiling_api platform c_sec dl nnopbase pthread)
"""


def manifest_for(schema_path: Path, cases_path: Path, batches: list[KernelBatch], batch_size: int) -> dict[str, Any]:
    tick_offset = 0
    kernel_items = []
    for batch in batches:
        cce_arch = "dav-c220" if batch.architecture == "mix" else f"dav-c220-{batch.architecture}"
        case_items = []
        for case in batch.cases:
            case_items.append(
                {
                    "case_id": case.case_id,
                    "case_index": case.case_index,
                    "case_name": case.case_name,
                    "case_format": case.case_format,
                    "source_file": str(case.source),
                    "source_case_index": case.source_case_index,
                    "namespace": case.namespace,
                    "api": case.api,
                    "overload_index": case.overload_index,
                    "signature_id": case.signature_id,
                    "semantic_validation": case.semantic_validation,
                    "input_values": case.input_values,
                    "normalized_input": case.normalized_input,
                    "tick_offset": tick_offset,
                    "workspace_base": case.workspace_base,
                    "tile_addresses": {
                        name: value.tile_address
                        for name, value in case.parameters.items()
                        if value.tile_address is not None
                    },
                    "gm_offsets": {
                        name: {"offset": value.gm_offset, "size": value.gm_bytes}
                        for name, value in case.parameters.items()
                        if value.gm_offset is not None
                    },
                    "initialization": {
                        name: {
                            "policy": value.init,
                            "staging_offset": value.init_gm_offset,
                        }
                        for name, value in case.parameters.items()
                        if value.init is not None
                    },
                }
            )
            tick_offset += SAMPLE_COUNT
        kernel_items.append(
            {
                "name": batch.stem,
                "source": f"{batch.stem}.cpp",
                "initialization": f"{batch.stem}_init.bin",
                "architecture": cce_arch,
                "workspace_size": batch.workspace_size,
                "cases": case_items,
            }
        )
    return {
        "format_version": 2,
        "generator_version": GENERATOR_VERSION,
        "schema": str(schema_path),
        "cases_directory": str(cases_path),
        "batch_size": batch_size,
        "warmup_count": WARMUP_COUNT,
        "sample_count": SAMPLE_COUNT,
        "case_count": sum(len(batch.cases) for batch in batches),
        "kernels": kernel_items,
    }
