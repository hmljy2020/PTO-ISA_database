"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Explicit validation and source generation for TGATHER overload 2.
"""

from __future__ import annotations

from pathlib import Path
from string import Template
from typing import Any

from ..model import RecipeError, RecipeResult


NAMESPACE = "pto"
API = "TGATHER"
SUPPORTED_SIGNATURES = frozenset({"sha256:9b1a27a28b544b02a252abc0c491a409da791900084a6eaad5f9873e769209d7"})
TEMPLATE_PATH = Path(__file__).with_name("kernel.cpp.in")
MASK_PATTERNS = {
    name: f"MaskPattern::{name}" for name in ("P0101", "P1010", "P0001", "P0010", "P0100", "P1000", "P1111")
}
GATHER_AXES = {name: f"GatherAxis::{name}" for name in ("GATHER_ROW", "GATHER_COL")}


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
    if tile.get("dtype") != "float":
        raise RecipeError(source, f"{path}.tile.dtype", "must be float")
    valid_shape = tile.get("valid_shape", tile["shape"])
    if any(valid > size for valid, size in zip(valid_shape, tile["shape"])):
        raise RecipeError(source, f"{path}.tile.valid_shape", "must not exceed shape")
    return tile


def generate(
    case: dict[str, Any], signature_id: str, case_index: int, source: Path, base: str
) -> RecipeResult:
    if signature_id not in SUPPORTED_SIGNATURES:
        raise RecipeError(source, base, f"unsupported TGATHER signature {signature_id}")
    if set(case["args"]) != {"dst", "src"}:
        raise RecipeError(source, f"{base}.args", "must contain exactly dst and src")
    templates = case.get("template_arguments", {})
    if set(templates) - {"maskPattern", "gatherType"}:
        raise RecipeError(source, f"{base}.template_arguments", "only maskPattern and gatherType are supported")
    mask_pattern = templates.get("maskPattern", "P1111")
    if not isinstance(mask_pattern, str) or mask_pattern not in MASK_PATTERNS:
        raise RecipeError(source, f"{base}.template_arguments.maskPattern", f"unsupported MaskPattern {mask_pattern!r}")
    gather_axis = templates.get("gatherType", "GATHER_ROW")
    if not isinstance(gather_axis, str) or gather_axis not in GATHER_AXES:
        raise RecipeError(source, f"{base}.template_arguments.gatherType", f"unsupported GatherAxis {gather_axis!r}")
    if not case.get("measurement", {}).get("reset_before_each", True):
        raise RecipeError(source, f"{base}.measurement.reset_before_each", "false is not currently supported")

    dst = _tile(case, "dst", source, base)
    src = _tile(case, "src", source, base)
    dst_valid = dst.get("valid_shape", dst["shape"])
    src_valid = src.get("valid_shape", src["shape"])
    if dst_valid != src_valid:
        raise RecipeError(source, f"{base}.args.src.tile.valid_shape", "must match dst valid_shape")
    if dst["shape"] != dst_valid:
        raise RecipeError(source, f"{base}.args.dst.tile.valid_shape", "dst valid_shape must equal shape")

    src_rows, src_cols = src["shape"]
    valid_rows, valid_cols = src_valid
    dst_rows, dst_cols = dst["shape"]
    src_bytes = src_rows * src_cols * 4
    dst_address = (src_bytes + 31) // 32 * 32
    if dst_address + dst_rows * dst_cols * 4 > 192 * 1024:
        raise RecipeError(source, f"{base}.args", "TGATHER tiles exceed vector storage capacity")
    values = {
        "case_index": case_index,
        "src_rows": src_rows,
        "src_cols": src_cols,
        "valid_rows": valid_rows,
        "valid_cols": valid_cols,
        "dst_rows": dst_rows,
        "dst_cols": dst_cols,
        "dst_address": dst_address,
        "mask_pattern": MASK_PATTERNS[mask_pattern],
        "gather_axis": GATHER_AXES[gather_axis],
    }
    try:
        rendered = Template(TEMPLATE_PATH.read_text(encoding="utf-8")).substitute(values)
    except (KeyError, ValueError) as error:
        raise RecipeError(source, base, f"invalid TGATHER template: {error}") from error
    return RecipeResult("dav-c220-vec", rendered)
