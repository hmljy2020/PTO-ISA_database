"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Explicit validation and source generation for TADD.
"""

from __future__ import annotations

from pathlib import Path
from string import Template
from typing import Any

from ..model import RecipeError, RecipeResult


NAMESPACE = "pto"
API = "TADD"
SUPPORTED_SIGNATURES = frozenset({"sha256:a01d83773cff9d3ff3352d7a6425af10d366dcb8843a7f308b9fa47ad1477be7"})
TEMPLATE_PATH = Path(__file__).with_name("kernel.cpp.in")
DTYPE_BYTES = {"float": 4}


def _tile(case: dict[str, Any], name: str, source: Path, base: str) -> dict[str, Any]:
    path = f"{base}.args.{name}"
    value = case["args"].get(name)
    if not isinstance(value, dict) or set(value) != {"tile"}:
        raise RecipeError(source, path, "must contain exactly one direct tile resource")
    tile = value["tile"]
    if set(tile) - {"memory", "dtype", "shape", "valid_shape"}:
        raise RecipeError(source, f"{path}.tile", "only memory, dtype, shape, and valid_shape are supported")
    if tile.get("memory") != "vec":
        raise RecipeError(source, f"{path}.tile.memory", "must be vec")
    if tile.get("dtype") not in DTYPE_BYTES:
        raise RecipeError(source, f"{path}.tile.dtype", "only float is currently supported")
    shape = tile["shape"]
    if tile.get("valid_shape", shape) != shape:
        raise RecipeError(source, f"{path}.tile.valid_shape", "must equal shape")
    return tile


def generate(
    case: dict[str, Any], signature_id: str, case_index: int, source: Path, base: str
) -> RecipeResult:
    if signature_id not in SUPPORTED_SIGNATURES:
        raise RecipeError(source, base, f"unsupported TADD signature {signature_id}")
    if set(case["args"]) != {"dst", "src0", "src1"}:
        raise RecipeError(source, f"{base}.args", "must contain exactly dst, src0, and src1")
    if case.get("template_arguments", {}):
        raise RecipeError(source, f"{base}.template_arguments", "must be empty")
    if not case.get("measurement", {}).get("reset_before_each", True):
        raise RecipeError(source, f"{base}.measurement.reset_before_each", "false is not currently supported")

    dst = _tile(case, "dst", source, base)
    src0 = _tile(case, "src0", source, base)
    src1 = _tile(case, "src1", source, base)
    expected = (dst["dtype"], dst["shape"])
    if (src0["dtype"], src0["shape"]) != expected:
        raise RecipeError(source, f"{base}.args.src0.tile", "dtype and shape must match dst")
    if (src1["dtype"], src1["shape"]) != expected:
        raise RecipeError(source, f"{base}.args.src1.tile", "dtype and shape must match dst")

    rows, cols = dst["shape"]
    tile_bytes = rows * cols * DTYPE_BYTES[dst["dtype"]]
    aligned_tile_bytes = (tile_bytes + 31) // 32 * 32
    if aligned_tile_bytes * 2 + tile_bytes > 192 * 1024:
        raise RecipeError(source, f"{base}.args", "three TADD tiles exceed vector storage capacity")
    values = {
        "case_index": case_index,
        "dtype": dst["dtype"],
        "rows": rows,
        "cols": cols,
        "src0_address": aligned_tile_bytes,
        "src1_address": aligned_tile_bytes * 2,
    }
    try:
        rendered = Template(TEMPLATE_PATH.read_text(encoding="utf-8")).substitute(values)
    except (KeyError, ValueError) as error:
        raise RecipeError(source, base, f"invalid TADD template: {error}") from error
    return RecipeResult("dav-c220-vec", rendered)
