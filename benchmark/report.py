"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.


Build generation-only capability reports from catalog and resolver public interfaces.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import catalog
from .cases import (
    PARTIAL_SEMANTIC_APIS,
    PRIMITIVES,
    UNSUPPORTED_TYPES,
    GenerationError,
    ResolvedCase,
    SchemaResolver,
)
from .codegen import render_case
from .plan import plan_case


def minimal_value(
    resolver: SchemaResolver,
    descriptor: dict[str, Any],
    api_name: str,
    parameter_name: str,
    is_template: bool = False,
) -> Any:
    if "default" in descriptor:
        return descriptor["default"]
    refs = catalog.descriptor_refs(descriptor)
    if "pto::Tile" in refs:
        value = {
            "tile_type": "Vec",
            "dtype": "float",
            "rows": 8,
            "cols": 8,
            "valid_rows": 8,
            "valid_cols": 8,
        }
        if descriptor.get("deduced_type_group") == 1:
            value["base_layout"] = "ColMajor"
        return value
    ref = next((item for item in refs if item not in UNSUPPORTED_TYPES), refs[0] if refs else "")
    if ref in {"pto::TileLeft", "pto::TileRight", "pto::TileAcc"}:
        dtype = "float"
        if api_name == "TMATMUL" and ref in {"pto::TileLeft", "pto::TileRight"}:
            dtype = "half"
        return {"dtype": dtype, "rows": 16, "cols": 16, "valid_rows": 16, "valid_cols": 16}
    if ref == "pto::GlobalTensor":
        dimensions = {f"n{index}": 1 if index < 5 else 8 for index in range(1, 6)}
        strides = {"n1": 8, "n2": 8, "n3": 8, "n4": 8, "n5": 1}
        return {"dtype": "float", "shape": dimensions, "stride": strides}
    if ref == "pto::Event":
        return []
    if ref == "pto::DType":
        return "float"
    if ref in resolver.enums:
        values = resolver.enums[ref].get("values", [])
        if not values:
            raise ValueError(f"enum {ref} has no values")
        return values[0]["name"]
    if "." in ref:
        return 1
    if ref == "bool":
        return False
    if ref in PRIMITIVES:
        return 1.0 if ref in {"float", "half", "bfloat16_t"} else 1
    if is_template and ref in resolver.types and ref == "pto::DType":
        return "float"
    raise ValueError(f"unsupported type {ref or '<missing>'}")


def build_capability_report(
    schema: dict[str, Any], schema_path: Path, generated_cases: list[ResolvedCase] | None = None
) -> dict[str, Any]:
    resolver = SchemaResolver(schema, schema_path, allow_unverified=True)
    generated_signatures = {case.signature_id for case in generated_cases or []}
    overload_items = []
    synthetic_index = 0
    for api in schema.get("apis", []):
        namespace = api.get("namespace", "")
        for overload in api.get("overloads", []):
            signature_id = resolver.catalog.signature(overload)
            item = {
                "namespace": namespace,
                "api": api["name"],
                "overload_index": overload["overload_index"],
                "signature_id": signature_id,
                "cataloged": True,
                "resolved": "not_tested",
                "generated": "passed" if signature_id in generated_signatures else "not_tested",
                "compiled": "not_tested",
                "executed": "not_tested",
                "semantic_profile": (
                    "partial" if api["name"] in PARTIAL_SEMANTIC_APIS else "structural_only"
                ),
                "reason_code": None,
                "reason": None,
            }
            try:
                if namespace.startswith("pto::comm"):
                    raise ValueError("communication_api")
                template_values = {
                    descriptor["name"]: minimal_value(
                        resolver, descriptor, api["name"], descriptor["name"], is_template=True
                    )
                    for descriptor in overload.get("template_parameters", [])
                }
                parameter_values = {
                    descriptor["name"]: minimal_value(resolver, descriptor, api["name"], descriptor["name"])
                    for descriptor in overload.get("parameters", [])
                }
                document = {
                    "namespace": namespace,
                    "api": api["name"],
                    "cases": [
                        {
                            "overload_index": overload["overload_index"],
                            "input_values": {
                                "template_parameters": template_values,
                                "parameters": parameter_values,
                            },
                        }
                    ],
                }
                cases = resolver.resolve_document(schema_path, document, synthetic_index)
                synthetic_index += 1
                render_case(plan_case(cases[0]))
                item["resolved"] = "passed"
                if item["generated"] == "not_tested":
                    item["generated"] = "passed_minimal"
            except (GenerationError, KeyError, TypeError, ValueError) as error:
                message = str(error)
                item["resolved"] = "unsupported"
                item["generated"] = "unsupported"
                item["reason_code"] = "communication_api" if message == "communication_api" else "resolver_rejected"
                item["reason"] = message
            overload_items.append(item)
    counts: dict[str, int] = {}
    for item in overload_items:
        key = item["generated"]
        counts[key] = counts.get(key, 0) + 1
    return {
        "format_version": 1,
        "catalog": str(schema_path),
        "api_count": len(schema.get("apis", [])),
        "overload_count": len(overload_items),
        "generated_counts": counts,
        "coverage_claim": "generation_only",
        "coverage_validated": False,
        "overloads": overload_items,
    }
