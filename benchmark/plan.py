"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Build an address-bearing execution plan without modifying resolved benchmark cases.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path

from .cases import (
    ALIGNMENT,
    TILE_CAPACITY,
    GenerationError,
    ParameterValue,
    ResolvedCase,
    align_up,
)


@dataclass
class PlannedParameter(ParameterValue):
    tile_address: int | None = None
    gm_offset: int | None = None
    init_gm_offset: int | None = None


@dataclass
class PlannedCase(ResolvedCase):
    parameters: dict[str, PlannedParameter]
    workspace_size: int = ALIGNMENT
    workspace_base: int = 0


@dataclass
class KernelBatch:
    architecture: str
    index: int
    cases: list[PlannedCase]

    @property
    def stem(self) -> str:
        return f"kernel_{self.architecture}_{self.index:03d}"

    @property
    def symbol_suffix(self) -> str:
        return f"{self.architecture.title()}{self.index:03d}"

    @property
    def workspace_size(self) -> int:
        return max(
            (case.workspace_base + case.workspace_size for case in self.cases),
            default=ALIGNMENT,
        )


def _fail(source: Path, path: str, message: str) -> None:
    raise GenerationError(source, path, message)


def _reject_overlap(
    intervals: list[tuple[int, int, str, bool]],
    start: int,
    end: int,
    parameter: ParameterValue,
    source: Path,
    path: str,
) -> None:
    for other_start, other_end, other_name, other_allowed in intervals:
        if start < other_end and other_start < end and not (parameter.allow_overlap and other_allowed):
            _fail(
                source,
                f"{path}.input_values.parameters.{parameter.name}.address",
                f"overlaps {other_name}; use alias or allow_overlap on both resources",
            )


def plan_case(case: ResolvedCase) -> PlannedCase:
    normalized = copy.deepcopy(case)
    parameters = {
        name: PlannedParameter(**vars(parameter)) for name, parameter in normalized.parameters.items()
    }
    planned = PlannedCase(**{**vars(normalized), "parameters": parameters})
    source = planned.source
    path = f"$.cases[{planned.source_case_index}]"

    def root_name(name: str, visiting: set[str] | None = None) -> str:
        visiting = visiting or set()
        if name in visiting:
            _fail(source, f"{path}.input_values.parameters.{name}", "cyclic resource alias")
        visiting.add(name)
        parameter = parameters[name]
        if parameter.alias_of is None:
            return name
        if parameter.alias_of not in parameters:
            _fail(source, f"{path}.input_values.parameters.{name}", "alias target does not exist")
        target = parameters[parameter.alias_of]
        parameter_type = parameter.struct.cpp_type if parameter.struct is not None else parameter.cpp_type
        target_type = target.struct.cpp_type if target.struct is not None else target.cpp_type
        if parameter.type_ref != target.type_ref or parameter_type != target_type:
            _fail(source, f"{path}.input_values.parameters.{name}", "alias target has an incompatible type")
        return root_name(parameter.alias_of, visiting)

    roots = {name: root_name(name) for name, item in parameters.items() if item.resource_id is not None}
    for name, root in roots.items():
        parameters[name].resource_id = root
    resource_groups: dict[str, list[ParameterValue]] = {}
    for parameter in parameters.values():
        if parameter.resource_id is not None:
            resource_groups.setdefault(parameter.resource_id, []).append(parameter)
    for values in resource_groups.values():
        initializer = next((item.init for item in values if item.init is not None), None)
        if initializer is not None:
            for item in values:
                item.init = initializer

    tile_intervals: dict[str, list[tuple[int, int, str, bool]]] = {}
    tile_next: dict[str, int] = {}
    for name, parameter in parameters.items():
        if parameter.tile_type is None or roots[name] != name:
            continue
        offset = parameter.explicit_address
        if offset is None:
            offset = align_up(tile_next.get(parameter.tile_type, 0))
        if offset % ALIGNMENT != 0:
            _fail(source, f"{path}.input_values.parameters.{name}.address", f"must be aligned to {ALIGNMENT} bytes")
        end = offset + parameter.tile_bytes
        capacity = TILE_CAPACITY[parameter.tile_type]
        if end > capacity:
            _fail(
                source,
                f"{path}.input_values.parameters.{name}",
                f"planned {parameter.tile_type} address range [{offset}, {end}) exceeds {capacity} bytes",
            )
        intervals = tile_intervals.setdefault(parameter.tile_type, [])
        _reject_overlap(intervals, offset, end, parameter, source, path)
        intervals.append((offset, end, name, parameter.allow_overlap))
        tile_next[parameter.tile_type] = max(tile_next.get(parameter.tile_type, 0), end)
        parameter.tile_address = offset
    for name, root in roots.items():
        if parameters[name].tile_type is not None and name != root:
            parameters[name].tile_address = parameters[root].tile_address

    gm_intervals: list[tuple[int, int, str, bool]] = []
    gm_next = 0
    for name, parameter in parameters.items():
        if parameter.type_ref != "pto::GlobalTensor" or roots[name] != name:
            continue
        offset = parameter.explicit_address
        if offset is None:
            offset = align_up(gm_next)
        if offset % ALIGNMENT != 0:
            _fail(source, f"{path}.input_values.parameters.{name}.address", f"must be aligned to {ALIGNMENT} bytes")
        end = offset + parameter.gm_bytes
        _reject_overlap(gm_intervals, offset, end, parameter, source, path)
        gm_intervals.append((offset, end, name, parameter.allow_overlap))
        gm_next = max(gm_next, end)
        parameter.gm_offset = offset
    for name, root in roots.items():
        if parameters[name].type_ref == "pto::GlobalTensor" and name != root:
            parameters[name].gm_offset = parameters[root].gm_offset

    gm_next = align_up(gm_next)
    for values in resource_groups.values():
        if not any(item.tile_type is not None for item in values):
            continue
        initializer = next((item for item in values if item.init is not None), None)
        if initializer is None:
            continue
        for item in values:
            if item.tile_type == "Acc" and item.access in {"read", "readwrite"}:
                _fail(
                    source,
                    f"{path}.input_values.parameters.{item.name}",
                    "readable Acc Tile initialization is not supported",
                )
        size = max(item.tile_bytes for item in values)
        for item in values:
            item.init = initializer.init
            item.init_gm_offset = gm_next
        gm_next = align_up(gm_next + size)
    planned.workspace_size = max(ALIGNMENT, align_up(gm_next))
    return planned


def make_batches(cases: list[ResolvedCase], batch_size: int) -> list[KernelBatch]:
    if batch_size <= 0:
        raise GenerationError("--batch-size", "$", "must be greater than zero")
    batches: list[KernelBatch] = []
    for architecture in ("vec", "cube", "mix"):
        matching = [plan_case(case) for case in cases if case.architecture == architecture]
        for index, start in enumerate(range(0, len(matching), batch_size)):
            batch_cases = matching[start : start + batch_size]
            workspace_base = 0
            for case in batch_cases:
                case.workspace_base = align_up(workspace_base)
                for parameter in case.parameters.values():
                    if parameter.gm_offset is not None:
                        parameter.gm_offset += case.workspace_base
                    if parameter.init_gm_offset is not None:
                        parameter.init_gm_offset += case.workspace_base
                workspace_base = case.workspace_base + case.workspace_size
            batches.append(KernelBatch(architecture, index, batch_cases))
    return batches
