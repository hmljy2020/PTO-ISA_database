"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Explicit validation and source generation for TCVT overload 2.
"""

from __future__ import annotations

from pathlib import Path
from string import Template
from typing import Any

from ..model import RecipeError, RecipeResult


NAMESPACE = "pto"
API = "TCVT"
SUPPORTED_SIGNATURES = frozenset({"sha256:33472d0c819b844d374d5aa7a5dc8e9f0acec96efb414fa5efc134d25e1d3768"})
TEMPLATE_PATH = Path(__file__).with_name("kernel.cpp.in")
DTYPE_BYTES = {"float": 4, "int32_t": 4}
ROUND_MODES = {
    name: f"RoundMode::{name}"
    for name in ("CAST_NONE", "CAST_RINT", "CAST_ROUND", "CAST_FLOOR", "CAST_CEIL", "CAST_TRUNC", "CAST_ODD")
}
SATURATION_MODES = {name: f"SaturationMode::{name}" for name in ("ON", "OFF")}


def _tile(case: dict[str, Any], name: str, dtype: str, source: Path, base: str) -> dict[str, Any]:
    path = f"{base}.args.{name}"
    value = case["args"].get(name)
    if not isinstance(value, dict) or set(value) != {"tile"}:
        raise RecipeError(source, path, "must contain exactly one direct tile resource")
    tile = value["tile"]
    if set(tile) - {"memory", "dtype", "shape", "valid_shape"}:
        raise RecipeError(source, f"{path}.tile", "only memory, dtype, shape, and valid_shape are supported")
    if tile.get("memory") != "vec":
        raise RecipeError(source, f"{path}.tile.memory", "must be vec")
    if tile.get("dtype") != dtype:
        raise RecipeError(source, f"{path}.tile.dtype", f"must be {dtype}")
    if tile.get("valid_shape", tile["shape"]) != tile["shape"]:
        raise RecipeError(source, f"{path}.tile.valid_shape", "must equal shape")
    return tile


def generate(
    case: dict[str, Any], signature_id: str, case_index: int, source: Path, base: str
) -> RecipeResult:
    if signature_id not in SUPPORTED_SIGNATURES:
        raise RecipeError(source, base, f"unsupported TCVT signature {signature_id}")
    if set(case["args"]) != {"dst", "src", "mode", "satMode"}:
        raise RecipeError(source, f"{base}.args", "must contain exactly dst, src, mode, and satMode")
    templates = case.get("template_arguments", {})
    if set(templates) - {"NeedSetCtrl"}:
        raise RecipeError(source, f"{base}.template_arguments", "only NeedSetCtrl is supported")
    need_set_ctrl = templates.get("NeedSetCtrl", True)
    if not isinstance(need_set_ctrl, bool):
        raise RecipeError(source, f"{base}.template_arguments.NeedSetCtrl", "must be a boolean")
    if not case.get("measurement", {}).get("reset_before_each", True):
        raise RecipeError(source, f"{base}.measurement.reset_before_each", "false is not currently supported")

    dst = _tile(case, "dst", "int32_t", source, base)
    src = _tile(case, "src", "float", source, base)
    if src["shape"] != dst["shape"]:
        raise RecipeError(source, f"{base}.args.src.tile.shape", "must match dst shape")
    mode = case["args"]["mode"]
    if not isinstance(mode, str) or mode not in ROUND_MODES:
        raise RecipeError(source, f"{base}.args.mode", f"unsupported RoundMode {mode!r}")
    saturation = case["args"]["satMode"]
    if not isinstance(saturation, str) or saturation not in SATURATION_MODES:
        raise RecipeError(source, f"{base}.args.satMode", f"unsupported SaturationMode {saturation!r}")

    rows, cols = dst["shape"]
    dst_bytes = rows * cols * DTYPE_BYTES[dst["dtype"]]
    src_address = (dst_bytes + 31) // 32 * 32
    if src_address + rows * cols * DTYPE_BYTES[src["dtype"]] > 192 * 1024:
        raise RecipeError(source, f"{base}.args", "TCVT tiles exceed vector storage capacity")
    values = {
        "case_index": case_index,
        "rows": rows,
        "cols": cols,
        "src_address": src_address,
        "need_set_ctrl": str(need_set_ctrl).lower(),
        "round_mode": ROUND_MODES[mode],
        "saturation_mode": SATURATION_MODES[saturation],
    }
    try:
        rendered = Template(TEMPLATE_PATH.read_text(encoding="utf-8")).substitute(values)
    except (KeyError, ValueError) as error:
        raise RecipeError(source, base, f"invalid TCVT template: {error}") from error
    return RecipeResult("dav-c220-vec", rendered)
