"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Explicit validation and source generation for TSTORE overload 4.
"""

from __future__ import annotations

from pathlib import Path
from string import Template
from typing import Any

from ..model import RecipeError, RecipeResult


NAMESPACE = "pto"
API = "TSTORE"
SUPPORTED_SIGNATURES = frozenset({"sha256:4ea784c5460204d166efc70ca5c75d099be680b5fc3731bea7106502da2c0720"})
TEMPLATE_PATH = Path(__file__).with_name("kernel.cpp.in")
ATOMIC_TYPES = {name: f"AtomicType::{name}" for name in ("AtomicNone", "AtomicAdd")}
RELU_MODES = {name: f"ReluPreMode::{name}" for name in ("NoRelu", "NormalRelu")}


def _source_tile(case: dict[str, Any], source: Path, base: str) -> dict[str, Any]:
    path = f"{base}.args.src"
    value = case["args"].get("src")
    if not isinstance(value, dict) or set(value) != {"tile"}:
        raise RecipeError(source, path, "must contain exactly one direct tile resource")
    tile = value["tile"]
    if set(tile) - {"memory", "dtype", "shape", "valid_shape"}:
        raise RecipeError(source, f"{path}.tile", "only memory, dtype, shape, and valid_shape are supported")
    if tile.get("memory") != "acc":
        raise RecipeError(source, f"{path}.tile.memory", "must be acc")
    if tile.get("dtype") != "float":
        raise RecipeError(source, f"{path}.tile.dtype", "must be float")
    if tile.get("valid_shape", tile["shape"]) != tile["shape"]:
        raise RecipeError(source, f"{path}.tile.valid_shape", "must equal shape")
    rows, cols = tile["shape"]
    if rows * cols * 4 > 128 * 1024:
        raise RecipeError(source, f"{path}.tile.shape", "exceeds accumulator storage capacity")
    return tile


def _destination(case: dict[str, Any], rows: int, cols: int, source: Path, base: str) -> dict[str, Any]:
    path = f"{base}.args.dst"
    value = case["args"].get("dst")
    if not isinstance(value, dict) or set(value) != {"global"}:
        raise RecipeError(source, path, "must contain exactly one direct global resource")
    global_data = value["global"]
    if set(global_data) - {"dtype", "shape", "stride", "layout"}:
        raise RecipeError(source, f"{path}.global", "only dtype, shape, stride, and layout are supported")
    if global_data.get("dtype") != "float":
        raise RecipeError(source, f"{path}.global.dtype", "must be float")
    expected_shape = [1, 1, 1, rows, cols]
    if global_data.get("shape") != expected_shape:
        raise RecipeError(source, f"{path}.global.shape", f"must be {expected_shape}")
    expected_stride = [rows * cols, rows * cols, rows * cols, cols, 1]
    if global_data.get("stride", expected_stride) != expected_stride:
        raise RecipeError(source, f"{path}.global.stride", f"must be contiguous {expected_stride}")
    if global_data.get("layout") not in (None, "ND"):
        raise RecipeError(source, f"{path}.global.layout", "only ND layout is supported")
    return global_data


def generate(
    case: dict[str, Any], signature_id: str, case_index: int, source: Path, base: str
) -> RecipeResult:
    if signature_id not in SUPPORTED_SIGNATURES:
        raise RecipeError(source, base, f"unsupported TSTORE signature {signature_id}")
    if set(case["args"]) != {"dst", "src"}:
        raise RecipeError(source, f"{base}.args", "must contain exactly dst and src")
    templates = case.get("template_arguments", {})
    if set(templates) - {"atomicType", "reluPreMode"}:
        raise RecipeError(source, f"{base}.template_arguments", "only atomicType and reluPreMode are supported")
    if "reluPreMode" not in templates:
        raise RecipeError(source, f"{base}.template_arguments.reluPreMode", "is required for overload 4")
    atomic_type = templates.get("atomicType", "AtomicNone")
    if not isinstance(atomic_type, str) or atomic_type not in ATOMIC_TYPES:
        raise RecipeError(source, f"{base}.template_arguments.atomicType", f"unsupported AtomicType {atomic_type!r}")
    relu_mode = templates["reluPreMode"]
    if not isinstance(relu_mode, str) or relu_mode not in RELU_MODES:
        raise RecipeError(source, f"{base}.template_arguments.reluPreMode", f"unsupported ReluPreMode {relu_mode!r}")
    if not case.get("measurement", {}).get("reset_before_each", True):
        raise RecipeError(source, f"{base}.measurement.reset_before_each", "false is not currently supported")

    src = _source_tile(case, source, base)
    rows, cols = src["shape"]
    _destination(case, rows, cols, source, base)
    values = {
        "case_index": case_index,
        "rows": rows,
        "cols": cols,
        "shape_stride": rows * cols,
        "atomic_type": ATOMIC_TYPES[atomic_type],
        "relu_mode": RELU_MODES[relu_mode],
    }
    try:
        rendered = Template(TEMPLATE_PATH.read_text(encoding="utf-8")).substitute(values)
    except (KeyError, ValueError) as error:
        raise RecipeError(source, base, f"invalid TSTORE template: {error}") from error
    return RecipeResult("dav-c220-cube", rendered)
