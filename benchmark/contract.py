#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Public JSON format validation and stable content identifiers for PTO benchmarks.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

try:
    import jsonschema
except ImportError as error:  # pragma: no cover - depends on the developer environment.
    raise SystemExit("jsonschema is required for PTO benchmark format validation") from error


PROJECT_DIRECTORY = Path(__file__).resolve().parent.parent
CASE_SCHEMA_PATH = PROJECT_DIRECTORY / "contracts" / "benchmark_case.schema.json"
RESULT_SCHEMA_PATH = PROJECT_DIRECTORY / "contracts" / "benchmark_result.schema.json"
SHA256_PATTERN = "sha256:"


class ContractError(ValueError):
    def __init__(self, source: Path | str, path: str, message: str):
        self.source = source
        self.path = path
        self.message = message
        super().__init__(f"{source}:{path}: {message}")


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_json(value: Any, prefix: bool = False) -> str:
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
    return SHA256_PATTERN + digest if prefix else digest


def catalog_sha256(schema: dict[str, Any]) -> str:
    return sha256_json(schema)


def _json_path(parts: list[Any]) -> str:
    result = "$"
    for part in parts:
        if isinstance(part, int):
            result += f"[{part}]"
        elif str(part).isidentifier():
            result += f".{part}"
        else:
            result += f"[{part!r}]"
    return result


def validate_finite_numbers(value: Any, source: Path | str, path: str = "$") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ContractError(source, path, "non-finite JSON numbers are not allowed")
    if isinstance(value, dict):
        for key, item in value.items():
            validate_finite_numbers(item, source, f"{path}.{key}" if str(key).isidentifier() else f"{path}[{key!r}]")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            validate_finite_numbers(item, source, f"{path}[{index}]")


def validate_json(value: Any, schema_path: Path, source: Path | str) -> None:
    validate_finite_numbers(value, source)
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(value), key=lambda item: list(item.absolute_path))
    if errors:
        def leaf_errors(error: jsonschema.ValidationError) -> list[jsonschema.ValidationError]:
            if not error.context:
                return [error]
            return [leaf for child in error.context for leaf in leaf_errors(child)]

        error = max(leaf_errors(errors[0]), key=lambda item: len(item.absolute_path))
        raise ContractError(source, _json_path(list(error.absolute_path)), error.message)


def validate_case_document(document: Any, source: Path | str) -> None:
    validate_json(document, CASE_SCHEMA_PATH, source)


def validate_result_records(records: list[dict[str, Any]], source: Path | str) -> tuple[dict[str, Any], list[dict]]:
    for index, record in enumerate(records):
        validate_json(record, RESULT_SCHEMA_PATH, f"{source}:{index + 1}")
    sessions = [item for item in records if item["record_type"] == "session"]
    samples = [item for item in records if item["record_type"] == "sample"]
    if len(sessions) != 1:
        raise ValueError(f"{source}: expected exactly one session record")
    if not samples:
        raise ValueError(f"{source}: expected at least one sample record")
    session = sessions[0]
    frequency = session["sys_cnt_hz"]
    if frequency is not None and (not math.isfinite(frequency) or frequency <= 0):
        raise ValueError(f"{source}: session sys_cnt_hz must be a finite positive number or null")
    seen: set[tuple[str, int]] = set()
    for sample in samples:
        key = (sample["case_id"], sample["sample_index"])
        if key in seen:
            raise ValueError(f"{source}: duplicate sample {key[0]} index {key[1]}")
        seen.add(key)
        if sample["sample_index"] >= session["sample_count"]:
            raise ValueError(f"{source}: sample_index must be less than session sample_count")
    return session, samples
