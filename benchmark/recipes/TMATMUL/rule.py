"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Explicit validation and source generation for TMATMUL.
"""

from __future__ import annotations

from pathlib import Path
from string import Template
from typing import Any

from ..model import RecipeError, RecipeResult


NAMESPACE = "pto"
API = "TMATMUL"
SUPPORTED_SIGNATURES = frozenset({"sha256:5356749d8ebda6ad943b92afe5bc67a0ee51e9e1c7245984755dfed7ecda3c9b"})
TEMPLATE_PATH = Path(__file__).with_name("kernel.cpp.in")


def _tile(
    case: dict[str, Any], name: str, memory: str, dtype: str, source: Path, base: str
) -> dict[str, Any]:
    path = f"{base}.args.{name}"
    value = case["args"].get(name)
    if not isinstance(value, dict) or set(value) != {"tile"}:
        raise RecipeError(source, path, "must contain exactly one direct tile resource")
    tile = value["tile"]
    if set(tile) - {"memory", "dtype", "shape", "valid_shape"}:
        raise RecipeError(source, f"{path}.tile", "only memory, dtype, shape, and valid_shape are supported")
    if tile.get("memory") != memory:
        raise RecipeError(source, f"{path}.tile.memory", f"must be {memory}")
    if tile.get("dtype") != dtype:
        raise RecipeError(source, f"{path}.tile.dtype", f"must be {dtype}")
    shape = tile["shape"]
    if tile.get("valid_shape", shape) != shape:
        raise RecipeError(source, f"{path}.tile.valid_shape", "must equal shape")
    return tile


def generate(
    case: dict[str, Any], signature_id: str, case_index: int, source: Path, base: str
) -> RecipeResult:
    if signature_id not in SUPPORTED_SIGNATURES:
        raise RecipeError(source, base, f"unsupported TMATMUL signature {signature_id}")
    if set(case["args"]) != {"cMatrix", "aMatrix", "bMatrix"}:
        raise RecipeError(source, f"{base}.args", "must contain exactly cMatrix, aMatrix, and bMatrix")
    if case.get("template_arguments", {}):
        raise RecipeError(source, f"{base}.template_arguments", "must be empty")
    if not case.get("measurement", {}).get("reset_before_each", True):
        raise RecipeError(source, f"{base}.measurement.reset_before_each", "false is not currently supported")

    c_matrix = _tile(case, "cMatrix", "acc", "float", source, base)
    a_matrix = _tile(case, "aMatrix", "left", "half", source, base)
    b_matrix = _tile(case, "bMatrix", "right", "half", source, base)
    c_rows, c_cols = c_matrix["shape"]
    a_rows, a_cols = a_matrix["shape"]
    b_rows, b_cols = b_matrix["shape"]
    if a_rows != c_rows:
        raise RecipeError(source, f"{base}.args.aMatrix.tile.shape[0]", "must equal cMatrix rows")
    if a_cols != b_rows:
        raise RecipeError(source, f"{base}.args.bMatrix.tile.shape[0]", "must equal aMatrix columns")
    if b_cols != c_cols:
        raise RecipeError(source, f"{base}.args.bMatrix.tile.shape[1]", "must equal cMatrix columns")
    capacities = {
        "cMatrix": (c_rows * c_cols * 4, 128 * 1024),
        "aMatrix": (a_rows * a_cols * 2, 64 * 1024),
        "bMatrix": (b_rows * b_cols * 2, 64 * 1024),
    }
    for name, (size, capacity) in capacities.items():
        if size > capacity:
            raise RecipeError(source, f"{base}.args.{name}.tile.shape", "exceeds tile storage capacity")

    values = {
        "case_index": case_index,
        "c_rows": c_rows,
        "c_cols": c_cols,
        "a_rows": a_rows,
        "a_cols": a_cols,
        "b_rows": b_rows,
        "b_cols": b_cols,
    }
    try:
        rendered = Template(TEMPLATE_PATH.read_text(encoding="utf-8")).substitute(values)
    except (KeyError, ValueError) as error:
        raise RecipeError(source, base, f"invalid TMATMUL template: {error}") from error
    return RecipeResult("dav-c220-cube", rendered)
