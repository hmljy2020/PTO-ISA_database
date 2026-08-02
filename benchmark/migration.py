#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Convert the legacy reference stest YAML files to benchmark Case v2 JSON.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError as error:  # pragma: no cover - depends on the developer environment.
    raise SystemExit("PyYAML is required to migrate the reference benchmark cases") from error


from . import catalog
from .cases import GenerationError, SchemaResolver
from .plan import plan_case


PROJECT_DIRECTORY = Path(__file__).resolve().parent.parent


def split_arguments(value: Any) -> list[str]:
    if not isinstance(value, str):
        raise ValueError("op_args must be a comma-separated string")
    return [item.strip() for item in value.split(",") if item.strip()]


def integer_list(value: Any, field_name: str) -> list[int]:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a comma-separated string")
    result = [int(item.strip(), 0) for item in value.split(")")[0].split(",")]
    if not 1 <= len(result) <= 5:
        raise ValueError(f"{field_name} must contain between one and five dimensions")
    return result


def tile_resources(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for group in case.get("tile_groups", []):
        location = group.get("TileType", group.get("Loc", "TileType::Vec"))
        if not isinstance(location, str):
            raise ValueError("Tile location must be a string")
        memory = location.rsplit("::", 1)[-1].lower()
        tile = {
            "memory": memory,
            "dtype": group["Element"],
            "shape": [group["Rows"], group["Cols"]],
        }
        if "RowValid" in group or "ColValid" in group:
            tile["valid_shape"] = [group.get("RowValid", group["Rows"]), group.get("ColValid", group["Cols"])]
        if "BFractal" in group:
            tile["base_layout"] = group["BFractal"]
        for variable in group.get("variables", []):
            result[variable["name"]] = {"tile": dict(tile), "address": variable["address"]}
    return result


def global_resources(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for tensor in case.get("global_tensors", []):
        resource = {
            "global": {
                "dtype": tensor["dtype"],
                "shape": integer_list(tensor["shape_args"], "shape_args"),
                "stride": integer_list(tensor["stride_args"], "stride_args"),
                "layout": tensor.get("layout", "Layout::ND"),
            }
        }
        name = tensor["name"]
        result[name] = resource
        result[f"Tensor{name}"] = resource
    return result


def scalar_value(token: str) -> Any:
    if token == "true":
        return True
    if token == "false":
        return False
    try:
        return int(token, 0)
    except ValueError:
        pass
    try:
        return float(token.rstrip("f"))
    except ValueError:
        return token


def choose_overload(api: dict[str, Any], argument_count: int) -> dict[str, Any]:
    candidates = []
    for overload in api.get("overloads", []):
        non_event = [
            descriptor
            for descriptor in sorted(overload.get("parameters", []), key=lambda item: item.get("position", 0))
            if "pto::Event" not in catalog.descriptor_refs(descriptor)
        ]
        required = sum("default" not in item for item in non_event)
        if required <= argument_count <= len(non_event):
            candidates.append(overload)
    if len(candidates) != 1:
        raise ValueError(f"cannot select one overload from {len(candidates)} candidates")
    return candidates[0]


def init_for(name: str, has_resource: bool, upper_bound: int) -> dict[str, Any] | None:
    access = catalog.parameter_access("", name, has_resource)
    if access not in {"read", "readwrite"}:
        return None
    lowered = name.lower()
    if "mask" in lowered:
        return {"kind": "mask", "probability": 0.5, "seed": 1}
    if "idx" in lowered or "index" in lowered:
        return {"kind": "indices", "upper_bound": max(1, upper_bound), "seed": 1}
    return {"kind": "constant", "value": 1}


def convert_case(
    resolver: Any, api: dict[str, Any], source_case: dict[str, Any], source: Path, case_index: int
) -> dict[str, Any]:
    tokens = split_arguments(source_case["op_args"])
    overload = choose_overload(api, len(tokens))
    descriptors = [
        item
        for item in sorted(overload.get("parameters", []), key=lambda item: item.get("position", 0))
        if "pto::Event" not in catalog.descriptor_refs(item)
    ]
    resources = {**tile_resources(source_case), **global_resources(source_case)}
    args: dict[str, Any] = {}
    physical_resources: dict[tuple[Any, ...], str] = {}
    tile_sizes = [
        resource["tile"]["shape"][0] * resource["tile"]["shape"][1]
        for resource in resources.values()
        if "tile" in resource
    ]
    upper_bound = max(tile_sizes, default=1)
    for descriptor, token in zip(descriptors, tokens):
        name = descriptor["name"]
        if token not in resources:
            args[name] = scalar_value(token)
            continue
        resource = json.loads(json.dumps(resources[token]))
        if "tile" in resource:
            key = (
                "tile",
                resource["tile"]["memory"],
                resource["tile"]["dtype"],
                tuple(resource["tile"]["shape"]),
                str(resource.get("address")),
            )
        else:
            global_value = resource["global"]
            key = ("global", global_value["dtype"], tuple(global_value["shape"]), tuple(global_value["stride"]))
        if key in physical_resources:
            args[name] = {"alias": physical_resources[key]}
            continue
        physical_resources[key] = name
        policy = init_for(name, True, upper_bound)
        if policy is not None:
            resource["init"] = policy
        args[name] = resource
    case = {
        "name": str(source_case.get("case_name") or f"{api['name']}_{case_index}"),
        "overload_index": overload["overload_index"],
        "args": args,
    }
    document = {"format_version": 2, "api": api["name"], "cases": [case]}
    resolved = resolver.resolve_document(source, document, case_index)
    plan_case(resolved[0])
    return case


def migrate(schema_path: Path, source_directory: Path, output_directory: Path, report_path: Path) -> dict[str, Any]:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    resolver = SchemaResolver(schema, schema_path, allow_unverified=True)
    apis = {(item["namespace"], item["name"]): item for item in schema["apis"]}
    migrated: dict[str, list[dict[str, Any]]] = {}
    report_items = []
    global_index = 0
    for source in sorted(source_directory.glob("*.yaml")):
        cases = yaml.safe_load(source.read_text(encoding="utf-8")) or []
        for source_index, source_case in enumerate(cases):
            api_name = source_case.get("op_name")
            report = {
                "source_file": str(source),
                "source_case_index": source_index,
                "case_name": source_case.get("case_name"),
                "api": api_name,
            }
            try:
                if not isinstance(api_name, str) or ("pto", api_name) not in apis:
                    raise ValueError(f"unknown API {api_name!r}")
                converted = convert_case(resolver, apis[("pto", api_name)], source_case, source, global_index)
                migrated.setdefault(api_name, []).append(converted)
                report.update({"status": "migrated", "reason_code": None, "reason": None})
            except (GenerationError, KeyError, TypeError, ValueError) as error:
                report.update({"status": "blocked", "reason_code": "conversion_rejected", "reason": str(error)})
            report_items.append(report)
            global_index += 1
    output_directory.mkdir(parents=True, exist_ok=True)
    for api_name, cases in migrated.items():
        document = {"format_version": 2, "api": api_name, "cases": cases}
        (output_directory / f"{api_name}.json").write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    counts = {"migrated": 0, "blocked": 0}
    for item in report_items:
        counts[item["status"]] += 1
    report = {
        "format_version": 1,
        "source_file_count": len(list(source_directory.glob("*.yaml"))),
        "source_case_count": len(report_items),
        "counts": counts,
        "items": report_items,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Migrate reference PTO benchmark YAML to Case v2 JSON.")
    parser.add_argument(
        "--schema", type=Path, default=PROJECT_DIRECTORY / "catalogs" / "a2a3_api_catalog.json"
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=PROJECT_DIRECTORY / "third_party" / "pto-isa_benchmark" / "data" / "stests",
    )
    parser.add_argument("--output", type=Path, default=PROJECT_DIRECTORY / ".work" / "reference_cases")
    parser.add_argument(
        "--report",
        type=Path,
        default=PROJECT_DIRECTORY / ".work" / "reference_migration_report.json",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = migrate(args.schema, args.source, args.output, args.report)
    print(
        f"Processed {report['source_case_count']} reference cases: "
        f"{report['counts']['migrated']} migrated, {report['counts']['blocked']} blocked."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
