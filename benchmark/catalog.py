"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Public catalog queries and overload identities for PTO benchmarks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .contract import sha256_json


def qualified_name(item: dict[str, Any]) -> str:
    namespace = item.get("namespace", "")
    return f"{namespace}::{item['name']}" if namespace else item["name"]


def descriptor_refs(descriptor: dict[str, Any]) -> list[str]:
    return descriptor.get("type_refs") or ([descriptor["type_ref"]] if "type_ref" in descriptor else [])


def signature_payload(namespace: str, api_name: str, overload: dict[str, Any]) -> dict[str, Any]:
    return {
        "namespace": namespace,
        "api": api_name,
        "template_parameters": overload.get("template_parameters", []),
        "parameters": overload.get("parameters", []),
        "call_template_arguments": overload.get("call_template_arguments", []),
        "requires_distinct_deduced_types": overload.get("requires_distinct_deduced_types", False),
    }


def signature_id(namespace: str, api_name: str, overload: dict[str, Any]) -> str:
    return sha256_json(signature_payload(namespace, api_name, overload), prefix=True)


def parameter_access(api_name: str, name: str, has_resource: bool) -> str:
    if not has_resource:
        return "value"
    lowered = name.lower()
    if api_name in {"TLOAD", "TSTORE"}:
        return "write" if name == "dst" else "read"
    if api_name == "TMATMUL":
        return "write" if name == "cMatrix" else "read"
    if lowered.startswith(("dst", "out", "result")) or name == "cMatrix":
        return "write"
    if "tmp" in lowered or "scratch" in lowered:
        return "scratch"
    return "read"


class CatalogError(ValueError):
    def __init__(self, source: Path | str, path: str, message: str):
        self.source = source
        self.path = path
        self.message = message
        super().__init__(f"{source}:{path}: {message}")


class Catalog:
    def __init__(self, schema: dict[str, Any], source: Path | str):
        self.schema = schema
        self.source = source
        self.types = {qualified_name(item): item for item in schema.get("types", [])}
        self.enums = {qualified_name(item): item for item in schema.get("enums", [])}
        self.apis: dict[tuple[str, str], dict[str, Any]] = {}
        self._signatures: dict[int, str] = {}
        seen: dict[str, tuple[str, str, int]] = {}
        for api in schema.get("apis", []):
            key = (api.get("namespace", ""), api.get("name", ""))
            if key in self.apis:
                raise CatalogError(source, "$.apis", f"duplicate API {key[0]}::{key[1]}")
            self.apis[key] = api
            for overload in api.get("overloads", []):
                identifier = signature_id(key[0], key[1], overload)
                if identifier in seen:
                    previous = seen[identifier]
                    raise CatalogError(
                        source,
                        "$.apis",
                        f"duplicate semantic overload signature for {key[0]}::{key[1]} indexes "
                        f"{previous[2]} and {overload.get('overload_index')}",
                    )
                seen[identifier] = (key[0], key[1], overload.get("overload_index", -1))
                self._signatures[id(overload)] = identifier

    def api(self, namespace: str, name: str) -> dict[str, Any] | None:
        return self.apis.get((namespace, name))

    def overload_by_index(self, api: dict[str, Any], overload_index: int) -> dict[str, Any] | None:
        return next(
            (item for item in api.get("overloads", []) if item.get("overload_index") == overload_index), None
        )

    def overload_by_signature(self, api: dict[str, Any], identifier: str) -> dict[str, Any] | None:
        return next(
            (item for item in api.get("overloads", []) if self.signature(item) == identifier), None
        )

    def signature(self, overload: dict[str, Any]) -> str:
        return self._signatures[id(overload)]
