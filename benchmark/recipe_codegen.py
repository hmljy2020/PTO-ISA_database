"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Select Case v2 inputs supported by explicit per-API recipes and render their sources.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import contract
from .catalog import Catalog
from .recipes import RECIPES
from .recipes.model import RecipeError


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RecipeError(path, "$", str(error)) from error
    if not isinstance(value, dict):
        raise RecipeError(path, "$", "must be an object")
    return value


def _semantic_value(value: Any) -> Any:
    if isinstance(value, dict):
        ignored = {"address", "allow_overlap"} if set(value) & {"tile", "global", "like"} else set()
        return {key: _semantic_value(item) for key, item in value.items() if key not in ignored}
    if isinstance(value, list):
        return [_semantic_value(item) for item in value]
    return value


def _overload(
    catalog: Catalog,
    api: dict[str, Any],
    case: dict[str, Any],
    source: Path,
    base: str,
) -> tuple[dict[str, Any], str]:
    if "signature_id" in case:
        overload = catalog.overload_by_signature(api, case["signature_id"])
        path = f"{base}.signature_id"
        value = case["signature_id"]
    elif "overload_index" in case:
        overload = catalog.overload_by_index(api, case["overload_index"])
        path = f"{base}.overload_index"
        value = case["overload_index"]
    elif len(api.get("overloads", [])) == 1:
        overload = api["overloads"][0]
        path = base
        value = 0
    else:
        raise RecipeError(source, base, "signature_id or overload_index is required for an overloaded API")
    if overload is None:
        raise RecipeError(source, path, f"unknown overload {value!r}")
    return overload, catalog.signature(overload)


def _normalized_input(
    namespace: str,
    api_name: str,
    signature_id: str,
    case: dict[str, Any],
) -> dict[str, Any]:
    return {
        "namespace": namespace,
        "api": api_name,
        "signature_id": signature_id,
        "template_arguments": _semantic_value(case.get("template_arguments", {})),
        "args": {name: _semantic_value(value) for name, value in case["args"].items()},
    }


def _source_name(api_name: str, case_index: int) -> str:
    safe_api = re.sub(r"[^a-z0-9]+", "_", api_name.lower()).strip("_")
    return f"kernel_{safe_api}_{case_index:03}.cpp"


def generate_recipes(catalog_path: Path, cases_path: Path, output_path: Path) -> dict[str, Any]:
    schema = _load_json(catalog_path)
    catalog = Catalog(schema, catalog_path)
    if not cases_path.is_dir():
        raise RecipeError(cases_path, "$", "case directory does not exist")
    case_files = sorted(cases_path.glob("*.json"))
    if not case_files:
        raise RecipeError(cases_path, "$", "no case JSON files found")

    entries: list[dict[str, Any]] = []
    generated_sources: list[tuple[str, str]] = []
    seen_cases: dict[str, tuple[Path, int]] = {}
    case_index = 0
    for case_file in case_files:
        document = _load_json(case_file)
        contract.validate_case_document(document, case_file)
        namespace = document.get("namespace", "pto")
        api_name = document["api"]
        api = catalog.api(namespace, api_name)
        if api is None:
            raise RecipeError(case_file, "$.api", f"unknown API {namespace}::{api_name}")
        recipe = RECIPES.get((namespace, api_name))
        for source_case_index, case in enumerate(document["cases"]):
            base = f"$.cases[{source_case_index}]"
            overload, signature_id = _overload(catalog, api, case, case_file, base)
            normalized_input = _normalized_input(namespace, api_name, signature_id, case)
            case_id = contract.sha256_json(normalized_input)
            previous = seen_cases.get(case_id)
            if previous is not None:
                raise RecipeError(
                    case_file,
                    base,
                    f"duplicates semantic case {previous[0]}:$.cases[{previous[1]}]",
                )
            seen_cases[case_id] = (case_file, source_case_index)
            entry = {
                "source_file": str(case_file),
                "source_case_index": source_case_index,
                "case_name": case["name"],
                "namespace": namespace,
                "api": api_name,
                "overload_index": overload["overload_index"],
                "signature_id": signature_id,
                "case_id": case_id,
            }
            if recipe is None:
                entry.update(
                    {
                        "status": "unsupported",
                        "reason_code": "missing_recipe",
                        "reason": f"no explicit recipe for {namespace}::{api_name}",
                    }
                )
            elif signature_id not in recipe.SUPPORTED_SIGNATURES:
                entry.update(
                    {
                        "status": "unsupported",
                        "reason_code": "unsupported_signature",
                        "reason": f"recipe does not implement signature {signature_id}",
                    }
                )
            else:
                result = recipe.generate(case, signature_id, case_index, case_file, base)
                source_name = _source_name(api_name, case_index)
                entry.update(
                    {
                        "status": "supported",
                        "architecture": result.architecture,
                        "generated_source": f"sources/{source_name}",
                    }
                )
                generated_sources.append((source_name, result.source))
            entries.append(entry)
            case_index += 1

    supported = [entry for entry in entries if entry["status"] == "supported"]
    unsupported = [entry for entry in entries if entry["status"] == "unsupported"]
    report = {
        "format_version": 1,
        "catalog": str(catalog_path),
        "catalog_sha256": contract.catalog_sha256(schema),
        "case_count": len(entries),
        "counts": {"supported": len(supported), "unsupported": len(unsupported)},
        "supported": supported,
        "unsupported": unsupported,
    }
    source_directory = output_path / "sources"
    source_directory.mkdir(parents=True, exist_ok=True)
    for stale in source_directory.glob("kernel_*.cpp"):
        if re.fullmatch(r"kernel_[a-z0-9_]+_\d{3}\.cpp", stale.name):
            stale.unlink()
    for name, source in generated_sources:
        (source_directory / name).write_text(source, encoding="utf-8")
    (output_path / "selection.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report
