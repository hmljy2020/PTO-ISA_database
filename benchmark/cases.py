#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Resolve and semantically validate PTO benchmark Case documents.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


from . import catalog, contract


ALIGNMENT = 32
TILE_TYPES = {"pto::Tile", "pto::TileLeft", "pto::TileRight", "pto::TileAcc"}
UNSUPPORTED_TYPES = {
    "pto::ConvTile": "ConvTile",
    "pto::Tile*": "Tile pointer arrays",
    "pto::TPipe": "TPipe",
    "pto::MrgSortExecutedNumList": "MrgSortExecutedNumList",
    "pto::PrefetchAsyncContext": "asynchronous context",
    "pto::comm::AsyncSession": "asynchronous context",
}
PRIMITIVES = {
    "bool",
    "int",
    "size_t",
    "int8_t",
    "uint8_t",
    "int16_t",
    "uint16_t",
    "int32_t",
    "uint32_t",
    "int64_t",
    "uint64_t",
    "event_t",
    "half",
    "float",
    "bfloat16_t",
    "pto::int4b_t",
}
DTYPE_BYTES = {
    "bool": 1,
    "pto::int4b_t": 1,
    "int8_t": 1,
    "uint8_t": 1,
    "int16_t": 2,
    "uint16_t": 2,
    "half": 2,
    "bfloat16_t": 2,
    "int32_t": 4,
    "uint32_t": 4,
    "float": 4,
    "int64_t": 8,
    "uint64_t": 8,
}
TILE_CAPACITY = {
    "Vec": 192 * 1024,
    "Mat": 512 * 1024,
    "Left": 64 * 1024,
    "Right": 64 * 1024,
    "Acc": 128 * 1024,
}

ELEMENTWISE_BINARY_APIS = {
    "TADD",
    "TAND",
    "TDIV",
    "TFMOD",
    "TMAX",
    "TMIN",
    "TMUL",
    "TOR",
    "TREM",
    "TSHL",
    "TSHR",
    "TSUB",
    "TXOR",
}
ELEMENTWISE_UNARY_APIS = {
    "TABS",
    "TEXP",
    "TLRELU",
    "TLOG",
    "TNEG",
    "TNOT",
    "TRECIP",
    "TRELU",
    "TRSQRT",
    "TSQRT",
}
ELEMENTWISE_SCALAR_APIS = {
    "TADDS",
    "TDIVS",
    "TFMODS",
    "TMAXS",
    "TMINS",
    "TMULS",
    "TORS",
    "TREMS",
    "TSHLS",
    "TSHRS",
    "TSUBS",
    "TXORS",
}
PARTIAL_SEMANTIC_APIS = ELEMENTWISE_BINARY_APIS | ELEMENTWISE_UNARY_APIS | ELEMENTWISE_SCALAR_APIS | {
    "TCVT",
    "TLOAD",
    "TMATMUL",
    "TSTORE",
}


class GenerationError(ValueError):
    """A case or schema error with a source location."""

    def __init__(self, source: Path | str, path: str, message: str):
        super().__init__(f"{source}:{path}: {message}")


@dataclass
class FieldValue:
    value: Any
    cpp: str
    type_ref: str


@dataclass
class StructValue:
    type_ref: str
    cpp_type: str
    fields: dict[str, FieldValue | "StructValue"]
    constructor_args: list[str] = field(default_factory=list)


@dataclass
class ParameterValue:
    name: str
    type_ref: str
    cpp_expr: str
    cpp_type: str | None = None
    struct: StructValue | None = None
    omit_from_call: bool = False
    tile_type: str | None = None
    tile_bytes: int = 0
    gm_bytes: int = 0
    resource_id: str | None = None
    alias_of: str | None = None
    explicit_address: int | None = None
    allow_overlap: bool = False
    init: dict[str, Any] | None = None
    access: str = "value"
    value: Any = None


@dataclass(frozen=True)
class NormalizedCase:
    namespace: str
    api: str
    signature_id: str
    normalized_input: dict[str, Any]
    case_id: str


@dataclass
class ResolvedCase:
    source: Path
    source_case_index: int
    case_index: int
    overload_index: int
    input_values: dict[str, Any]
    overload: dict[str, Any]
    template_values: dict[str, FieldValue]
    parameters: dict[str, ParameterValue]
    parameter_order: list[str]
    architecture: str
    case_name: str
    case_format: int
    semantic_validation: str
    measurement: dict[str, Any]
    normalized: NormalizedCase

    @property
    def namespace(self) -> str:
        return self.normalized.namespace

    @property
    def api(self) -> str:
        return self.normalized.api

    @property
    def signature_id(self) -> str:
        return self.normalized.signature_id

    @property
    def normalized_input(self) -> dict[str, Any]:
        return self.normalized.normalized_input

    @property
    def case_id(self) -> str:
        return self.normalized.case_id


def align_up(value: int, alignment: int = ALIGNMENT) -> int:
    return math.ceil(value / alignment) * alignment


def json_path_key(path: str, key: str) -> str:
    return f"{path}.{key}" if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) else f"{path}[{key!r}]"


def cpp_identifier(name: str) -> str:
    pieces = re.findall(r"[A-Za-z0-9]+", name)
    return "".join(piece[:1].upper() + piece[1:] for piece in pieces) or "Value"


def cpp_literal(value: Any, type_ref: str) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        literal = repr(value)
        if type_ref == "float" and not literal.endswith("f"):
            literal += "f"
        return literal
    return str(value)


def struct_expression(value: StructValue) -> str:
    if value.constructor_args:
        return f"{value.cpp_type}({', '.join(value.constructor_args)})"
    return f"{value.cpp_type}()"


def dtype_field(value: StructValue, source: Path, path: str) -> str:
    dtype = value.fields.get("dtype")
    if not isinstance(dtype, FieldValue) or dtype.type_ref != "pto::DType":
        raise GenerationError(source, f"{path}.dtype", "dtype did not resolve")
    return str(dtype.value)


def integer_field(value: StructValue, name: str, source: Path, path: str) -> int:
    item = value.fields.get(name)
    if not isinstance(item, FieldValue) or not isinstance(item.value, int) or isinstance(item.value, bool):
        raise GenerationError(source, f"{path}.{name}", "must resolve to an integer")
    if item.value <= 0:
        raise GenerationError(source, f"{path}.{name}", "must be greater than zero")
    return item.value


class SchemaResolver:
    def __init__(self, schema: dict[str, Any], schema_path: Path, allow_unverified: bool = False):
        self.schema = schema
        self.schema_path = schema_path
        self.allow_unverified = allow_unverified
        try:
            self.catalog = catalog.Catalog(schema, schema_path)
        except catalog.CatalogError as error:
            raise GenerationError(error.source, error.path, error.message) from error
        self.types = self.catalog.types
        self.enums = self.catalog.enums
        self.apis = self.catalog.apis

    def fail(self, source: Path, path: str, message: str) -> None:
        raise GenerationError(source, path, message)

    def resolve_document(self, source: Path, document: Any, first_index: int) -> list[ResolvedCase]:
        if not isinstance(document, dict):
            self.fail(source, "$", "case document must be an object")
        try:
            contract.validate_finite_numbers(document, source)
        except contract.ContractError as error:
            self.fail(source, error.path, error.message)
        format_version = document.get("format_version", 1)
        if format_version not in (1, 2):
            self.fail(source, "$.format_version", "must be 1 or 2")
        if format_version == 2:
            try:
                contract.validate_case_document(document, source)
            except contract.ContractError as error:
                self.fail(source, error.path, error.message)
            return self._resolve_v2_document(source, document, first_index)
        allowed = {"namespace", "api", "cases", "format_version"}
        self._reject_unknown(document, allowed, source, "$")
        namespace = document.get("namespace", "pto")
        api_name = document.get("api")
        if not isinstance(namespace, str):
            self.fail(source, "$.namespace", "must be a string")
        if not isinstance(api_name, str):
            self.fail(source, "$.api", "is required and must be a string")
        if namespace.startswith("pto::comm"):
            self.fail(source, "$.namespace", "communication APIs are not supported")
        api = self.apis.get((namespace, api_name))
        if api is None:
            self.fail(source, "$.api", f"unknown API {namespace}::{api_name}")
        cases = document.get("cases")
        if not isinstance(cases, list) or not cases:
            self.fail(source, "$.cases", "is required and must be a non-empty array")
        resolved = []
        for index, case in enumerate(cases):
            resolved.append(
                self.resolve_case(
                    source,
                    index,
                    first_index + index,
                    namespace,
                    api_name,
                    api,
                    case,
                    case_format=1,
                    resource_options={},
                    case_name=f"{api_name}_{index}",
                    measurement={},
                )
            )
        return resolved

    def _resolve_v2_document(self, source: Path, document: dict[str, Any], first_index: int) -> list[ResolvedCase]:
        self._reject_unknown(document, {"format_version", "namespace", "api", "cases"}, source, "$")
        namespace = document.get("namespace", "pto")
        api_name = document.get("api")
        if not isinstance(namespace, str):
            self.fail(source, "$.namespace", "must be a string")
        if not isinstance(api_name, str):
            self.fail(source, "$.api", "is required and must be a string")
        if namespace.startswith("pto::comm"):
            self.fail(source, "$.namespace", "communication APIs are not supported")
        api = self.apis.get((namespace, api_name))
        if api is None:
            self.fail(source, "$.api", f"unknown API {namespace}::{api_name}")
        cases = document.get("cases")
        if not isinstance(cases, list) or not cases:
            self.fail(source, "$.cases", "is required and must be a non-empty array")

        resolved: list[ResolvedCase] = []
        for source_index, case in enumerate(cases):
            base = f"$.cases[{source_index}]"
            if not isinstance(case, dict):
                self.fail(source, base, "must be an object")
            self._reject_unknown(
                case,
                {
                    "name",
                    "signature_id",
                    "overload_index",
                    "template_arguments",
                    "args",
                    "measurement",
                },
                source,
                base,
            )
            name = case.get("name")
            if not isinstance(name, str) or not name:
                self.fail(source, f"{base}.name", "must be a non-empty string")
            overload = self._select_v2_overload(source, base, api, case)
            args = case.get("args")
            templates = case.get("template_arguments", {})
            measurement = case.get("measurement", {})
            if not isinstance(args, dict):
                self.fail(source, f"{base}.args", "must be an object")
            if not isinstance(templates, dict):
                self.fail(source, f"{base}.template_arguments", "must be an object")
            if not isinstance(measurement, dict):
                self.fail(source, f"{base}.measurement", "must be an object")
            self._reject_unknown(measurement, {"reset_before_each"}, source, f"{base}.measurement")
            if "reset_before_each" in measurement and not isinstance(measurement["reset_before_each"], bool):
                self.fail(source, f"{base}.measurement.reset_before_each", "must be a boolean")
            parameters, options = self._adapt_v2_args(source, base, overload, args)
            legacy_case = {
                "overload_index": overload["overload_index"],
                "input_values": {"template_parameters": templates, "parameters": parameters},
            }
            resolved.append(
                self.resolve_case(
                    source,
                    source_index,
                    first_index + source_index,
                    namespace,
                    api_name,
                    api,
                    legacy_case,
                    case_format=2,
                    resource_options=options,
                    case_name=name,
                    measurement=measurement,
                )
            )
        return resolved

    def _select_v2_overload(
        self, source: Path, base: str, api: dict[str, Any], case: dict[str, Any]
    ) -> dict[str, Any]:
        signature_id = case.get("signature_id")
        overload_index = case.get("overload_index")
        if signature_id is not None and overload_index is not None:
            self.fail(source, base, "signature_id and overload_index are mutually exclusive")
        overloads = api.get("overloads", [])
        if signature_id is not None:
            if not isinstance(signature_id, str):
                self.fail(source, f"{base}.signature_id", "must be a string")
            match = next((item for item in overloads if self.catalog.signature(item) == signature_id), None)
            if match is None:
                self.fail(source, f"{base}.signature_id", f"unknown signature {signature_id!r}")
            return match
        if overload_index is None:
            if len(overloads) == 1:
                return overloads[0]
            match = next((item for item in overloads if item.get("overload_index") == 0), None)
            if match is not None:
                return match
            self.fail(source, f"{base}.signature_id", "is required because the API has multiple overloads")
        if not isinstance(overload_index, int) or isinstance(overload_index, bool):
            self.fail(source, f"{base}.overload_index", "must be an integer")
        match = next((item for item in overloads if item.get("overload_index") == overload_index), None)
        if match is None:
            self.fail(source, f"{base}.overload_index", f"unknown overload {overload_index}")
        return match

    def _adapt_v2_args(
        self, source: Path, base: str, overload: dict[str, Any], args: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        descriptors = sorted(overload.get("parameters", []), key=lambda item: item.get("position", 0))
        known = {item["name"] for item in descriptors}
        self._reject_unknown(args, known, source, f"{base}.args")
        expanded: dict[str, Any] = {}
        options: dict[str, dict[str, Any]] = {}
        visiting: set[str] = set()

        def expand(name: str) -> Any:
            if name in expanded:
                return expanded[name]
            if name in visiting:
                self.fail(source, f"{base}.args.{name}", "cyclic alias/like reference")
            if name not in args:
                return None
            visiting.add(name)
            raw = args[name]
            path = json_path_key(f"{base}.args", name)
            if isinstance(raw, dict) and "alias" in raw:
                self._reject_unknown(raw, {"alias"}, source, path)
                target = raw["alias"]
                if not isinstance(target, str) or target not in known:
                    self.fail(source, f"{path}.alias", "must name another argument")
                target_value = expand(target)
                if target_value is None:
                    self.fail(source, f"{path}.alias", f"target {target!r} has no value")
                value = json.loads(json.dumps(target_value))
                options[name] = {"resource_id": target, "alias_of": target}
            elif isinstance(raw, dict) and "like" in raw:
                target = raw.get("like")
                if not isinstance(target, str) or target not in known:
                    self.fail(source, f"{path}.like", "must name another argument")
                target_value = expand(target)
                if target_value is None:
                    self.fail(source, f"{path}.like", f"target {target!r} has no value")
                self._reject_unknown(raw, {"like", "address", "init", "allow_overlap"}, source, path)
                value = json.loads(json.dumps(target_value))
                options[name] = self._resource_options(raw, name, source, path)
            elif isinstance(raw, dict) and ("tile" in raw or "global" in raw):
                value = self._compact_resource(raw, source, path)
                options[name] = self._resource_options(raw, name, source, path)
            else:
                value = raw
            visiting.remove(name)
            expanded[name] = value
            return value

        parameters: dict[str, Any] = {}
        for descriptor in descriptors:
            name = descriptor["name"]
            value = expand(name)
            if value is not None:
                parameters[name] = value
            elif descriptor.get("variadic") and self._has_ref(descriptor, "pto::Event"):
                parameters[name] = []
        return parameters, options

    def _resource_options(self, raw: dict[str, Any], name: str, source: Path, path: str) -> dict[str, Any]:
        address = raw.get("address")
        if isinstance(address, str):
            try:
                address = int(address, 0)
            except ValueError:
                self.fail(source, f"{path}.address", "must be an integer or C-style integer string")
        if address is not None and (not isinstance(address, int) or isinstance(address, bool) or address < 0):
            self.fail(source, f"{path}.address", "must be a non-negative integer")
        allow_overlap = raw.get("allow_overlap", False)
        if not isinstance(allow_overlap, bool):
            self.fail(source, f"{path}.allow_overlap", "must be a boolean")
        init = raw.get("init")
        if init is not None and not isinstance(init, dict):
            self.fail(source, f"{path}.init", "must be an object")
        return {
            "resource_id": name,
            "explicit_address": address,
            "allow_overlap": allow_overlap,
            "init": init,
        }

    def _compact_resource(self, raw: dict[str, Any], source: Path, path: str) -> dict[str, Any]:
        self._reject_unknown(raw, {"tile", "global", "address", "init", "allow_overlap"}, source, path)
        if "tile" in raw and "global" in raw:
            self.fail(source, path, "resource cannot contain both tile and global")
        if "tile" in raw:
            tile = raw["tile"]
            if not isinstance(tile, dict):
                self.fail(source, f"{path}.tile", "must be an object")
            self._reject_unknown(
                tile,
                {
                    "memory",
                    "dtype",
                    "shape",
                    "valid_shape",
                    "base_layout",
                    "secondary_layout",
                    "secondary_layout_size",
                    "pad_value",
                    "compact",
                },
                source,
                f"{path}.tile",
            )
            shape = tile.get("shape")
            if not isinstance(shape, list) or len(shape) != 2 or not all(isinstance(item, int) for item in shape):
                self.fail(source, f"{path}.tile.shape", "must contain exactly two integer dimensions")
            value = {"dtype": tile.get("dtype"), "rows": shape[0], "cols": shape[1]}
            memory = tile.get("memory")
            if memory is not None:
                if not isinstance(memory, str) or memory.lower() not in {"vec", "mat", "left", "right", "acc"}:
                    self.fail(source, f"{path}.tile.memory", "must be vec, mat, left, right, or acc")
                value["tile_type"] = memory.title()
            valid = tile.get("valid_shape")
            if valid is not None:
                if not isinstance(valid, list) or len(valid) != 2 or not all(isinstance(item, int) for item in valid):
                    self.fail(source, f"{path}.tile.valid_shape", "must contain exactly two integer dimensions")
                value.update({"valid_rows": valid[0], "valid_cols": valid[1]})
            for name in (
                "base_layout",
                "secondary_layout",
                "secondary_layout_size",
                "pad_value",
                "compact",
            ):
                if name in tile:
                    value[name] = tile[name]
            return value

        global_value = raw["global"]
        if not isinstance(global_value, dict):
            self.fail(source, f"{path}.global", "must be an object")
        self._reject_unknown(global_value, {"dtype", "shape", "stride", "layout"}, source, f"{path}.global")
        shape = self._normalize_5d(global_value.get("shape"), source, f"{path}.global.shape")
        stride_input = global_value.get("stride")
        if stride_input is None:
            stride = [1] * 5
            for index in range(3, -1, -1):
                stride[index] = stride[index + 1] * shape[index + 1]
        else:
            stride = self._normalize_5d(stride_input, source, f"{path}.global.stride")
        return {
            "dtype": global_value.get("dtype"),
            "shape": {f"n{index + 1}": value for index, value in enumerate(shape)},
            "stride": {f"n{index + 1}": value for index, value in enumerate(stride)},
            **({"layout": global_value["layout"]} if "layout" in global_value else {}),
        }

    def _normalize_5d(self, value: Any, source: Path, path: str) -> list[int]:
        if not isinstance(value, list) or not 1 <= len(value) <= 5:
            self.fail(source, path, "must contain between one and five dimensions")
        if not all(isinstance(item, int) and not isinstance(item, bool) and item > 0 for item in value):
            self.fail(source, path, "dimensions must be positive integers")
        return [1] * (5 - len(value)) + value

    def resolve_case(
        self,
        source: Path,
        source_case_index: int,
        case_index: int,
        namespace: str,
        api_name: str,
        api: dict[str, Any],
        case: Any,
        case_format: int = 1,
        resource_options: dict[str, dict[str, Any]] | None = None,
        case_name: str | None = None,
        measurement: dict[str, Any] | None = None,
    ) -> ResolvedCase:
        base = f"$.cases[{source_case_index}]"
        resource_options = resource_options or {}
        measurement = measurement or {}
        if not isinstance(case, dict):
            self.fail(source, base, "must be an object")
        self._reject_unknown(case, {"overload_index", "input_values"}, source, base)
        overload_index = case.get("overload_index")
        if not isinstance(overload_index, int) or isinstance(overload_index, bool):
            self.fail(source, f"{base}.overload_index", "is required and must be an integer")
        overload = next(
            (item for item in api.get("overloads", []) if item.get("overload_index") == overload_index), None
        )
        if overload is None:
            self.fail(
                source,
                f"{base}.overload_index",
                f"unknown overload {overload_index} for {namespace}::{api_name}",
            )
        values = case.get("input_values")
        if not isinstance(values, dict):
            self.fail(source, f"{base}.input_values", "is required and must be an object")
        self._reject_unknown(values, {"template_parameters", "parameters"}, source, f"{base}.input_values")
        template_input = values.get("template_parameters")
        parameter_input = values.get("parameters")
        if not isinstance(template_input, dict):
            self.fail(source, f"{base}.input_values.template_parameters", "is required and must be an object")
        if not isinstance(parameter_input, dict):
            self.fail(source, f"{base}.input_values.parameters", "is required and must be an object")

        template_values = self._resolve_named_scalars(
            overload.get("template_parameters", []), template_input, source, f"{base}.input_values.template_parameters"
        )
        descriptors = sorted(overload.get("parameters", []), key=lambda item: item.get("position", 0))
        known_names = {item["name"] for item in descriptors}
        self._reject_unknown(parameter_input, known_names, source, f"{base}.input_values.parameters")
        parameters: dict[str, ParameterValue] = {}
        for descriptor in descriptors:
            name = descriptor["name"]
            path = json_path_key(f"{base}.input_values.parameters", name)
            if name not in parameter_input:
                if descriptor.get("variadic") and self._has_ref(descriptor, "pto::Event"):
                    value: Any = []
                elif "default" in descriptor:
                    value = descriptor["default"]
                else:
                    self.fail(source, path, "required parameter is missing")
            else:
                value = parameter_input[name]
            parameters[name] = self._resolve_parameter(descriptor, value, source, path, parameters, case_index)

        for name, parameter in parameters.items():
            options = resource_options.get(name, {})
            parameter.resource_id = options.get("resource_id", name) if parameter.struct is not None else None
            parameter.alias_of = options.get("alias_of")
            parameter.explicit_address = options.get("explicit_address")
            parameter.allow_overlap = options.get("allow_overlap", False)
            parameter.access = catalog.parameter_access(api_name, name, parameter.struct is not None)
            init_path = (
                json_path_key(f"{base}.args", name)
                if case_format == 2
                else json_path_key(f"{base}.input_values.parameters", name)
            )
            parameter.init = self._validate_init(
                options.get("init"), parameter, source, init_path, case_format
            )

        self._validate_call_template_arguments(overload, template_values, parameters, source, base)
        self._validate_deduced_type_groups(overload, parameters, source, base)
        semantic_validation = self._validate_semantics(
            api_name, parameters, source, base, require_profile=case_format == 2 and not self.allow_unverified
        )
        architecture = self._architecture(parameters, source, base)
        signature_id = self.catalog.signature(overload)
        normalized_input = self._normalized_input(
            namespace,
            api_name,
            signature_id,
            template_values,
            parameters,
            measurement,
        )
        case_id = contract.sha256_json(normalized_input)
        return ResolvedCase(
            source=source,
            source_case_index=source_case_index,
            case_index=case_index,
            overload_index=overload_index,
            input_values=values,
            overload=overload,
            template_values=template_values,
            parameters=parameters,
            parameter_order=[item["name"] for item in descriptors],
            architecture=architecture,
            case_name=case_name or f"{api_name}_{source_case_index}",
            case_format=case_format,
            semantic_validation=semantic_validation,
            measurement={"reset_before_each": measurement.get("reset_before_each", True)},
            normalized=NormalizedCase(namespace, api_name, signature_id, normalized_input, case_id),
        )

    def _validate_init(
        self,
        init: Any,
        parameter: ParameterValue,
        source: Path,
        path: str,
        case_format: int,
    ) -> dict[str, Any] | None:
        if parameter.struct is None:
            if init is not None:
                self.fail(source, f"{path}.init", "is only valid for Tile and GlobalTensor resources")
            return None
        if init is None:
            if parameter.access in {"read", "readwrite"}:
                return {"kind": "constant", "value": 1, "implicit": True, "case_format": case_format}
            return None
        if parameter.access not in {"read", "readwrite"}:
            self.fail(source, f"{path}.init", f"is not allowed for a {parameter.access}-only parameter")
        allowed_by_kind = {
            "constant": {"kind", "value"},
            "random": {"kind", "range", "seed"},
            "sequence": {"kind", "start", "step"},
            "indices": {"kind", "upper_bound", "seed"},
            "mask": {"kind", "probability", "seed"},
        }
        kind = init.get("kind") if isinstance(init, dict) else None
        if kind not in allowed_by_kind:
            self.fail(source, f"{path}.init.kind", f"must be one of {sorted(allowed_by_kind)}")
        self._reject_unknown(init, allowed_by_kind[kind], source, f"{path}.init")
        result = dict(init)
        if kind == "constant":
            if "value" not in result or not isinstance(result["value"], (bool, int, float)):
                self.fail(source, f"{path}.init.value", "must be numeric or boolean")
        elif kind == "random":
            value_range = result.get("range")
            if (
                not isinstance(value_range, list)
                or len(value_range) != 2
                or not all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in value_range)
                or value_range[0] > value_range[1]
            ):
                self.fail(source, f"{path}.init.range", "must be an ordered numeric [min, max] pair")
            self._validate_seed(result, source, path)
        elif kind == "sequence":
            for field_name, default in (("start", 0), ("step", 1)):
                result.setdefault(field_name, default)
                if not isinstance(result[field_name], (int, float)) or isinstance(result[field_name], bool):
                    self.fail(source, f"{path}.init.{field_name}", "must be numeric")
        elif kind == "indices":
            upper_bound = result.get("upper_bound")
            if not isinstance(upper_bound, int) or isinstance(upper_bound, bool) or upper_bound <= 0:
                self.fail(source, f"{path}.init.upper_bound", "must be a positive integer")
            self._validate_seed(result, source, path)
        else:
            probability = result.get("probability", 0.5)
            if not isinstance(probability, (int, float)) or isinstance(probability, bool) or not 0 <= probability <= 1:
                self.fail(source, f"{path}.init.probability", "must be between 0 and 1")
            result["probability"] = probability
            self._validate_seed(result, source, path)
        return result

    def _validate_deduced_type_groups(
        self,
        overload: dict[str, Any],
        parameters: dict[str, ParameterValue],
        source: Path,
        base: str,
    ) -> None:
        groups: dict[int, list[ParameterValue]] = {}
        for descriptor in overload.get("parameters", []):
            group = descriptor.get("deduced_type_group")
            if group is None:
                continue
            parameter = parameters[descriptor["name"]]
            groups.setdefault(group, []).append(parameter)

        def deduced_type(parameter: ParameterValue) -> str:
            if parameter.struct is not None:
                return parameter.struct.cpp_type
            return parameter.cpp_type or parameter.type_ref

        for group, values in groups.items():
            cpp_types = {deduced_type(item) for item in values}
            if len(cpp_types) != 1:
                self.fail(source, base, f"deduced type group {group} requires identical C++ argument types")
        if overload.get("requires_distinct_deduced_types"):
            group_types = {deduced_type(values[0]) for values in groups.values() if values}
            if len(group_types) < 2:
                self.fail(source, base, "this overload requires at least two distinct deduced C++ argument types")

    def _validate_seed(self, init: dict[str, Any], source: Path, path: str) -> None:
        seed = init.get("seed", 0)
        if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
            self.fail(source, f"{path}.init.seed", "must be a non-negative integer")
        init["seed"] = seed

    def _validate_semantics(
        self,
        api_name: str,
        parameters: dict[str, ParameterValue],
        source: Path,
        base: str,
        require_profile: bool,
    ) -> str:
        for parameter in parameters.values():
            if parameter.tile_type is None or parameter.struct is None:
                continue
            rows = self._integer_field(parameter.struct, "rows", source, f"{base}.parameters.{parameter.name}")
            cols = self._integer_field(parameter.struct, "cols", source, f"{base}.parameters.{parameter.name}")
            valid_rows = self._integer_field(
                parameter.struct, "valid_rows", source, f"{base}.parameters.{parameter.name}"
            )
            valid_cols = self._integer_field(
                parameter.struct, "valid_cols", source, f"{base}.parameters.{parameter.name}"
            )
            if valid_rows > rows:
                self.fail(source, f"{base}.input_values.parameters.{parameter.name}.valid_rows", "must not exceed rows")
            if valid_cols > cols:
                self.fail(source, f"{base}.input_values.parameters.{parameter.name}.valid_cols", "must not exceed cols")

        tile_parameters = [item for item in parameters.values() if item.tile_type is not None]
        if api_name in ELEMENTWISE_BINARY_APIS and len(tile_parameters) >= 3:
            self._require_compatible_tiles(tile_parameters[:3], source, base, include_dtype=True)
        elif api_name in ELEMENTWISE_UNARY_APIS | ELEMENTWISE_SCALAR_APIS and len(tile_parameters) >= 2:
            self._require_compatible_tiles(tile_parameters[:2], source, base, include_dtype=True)
        elif api_name == "TCVT" and len(tile_parameters) >= 2:
            self._require_compatible_tiles(tile_parameters[:2], source, base, include_dtype=False)
        elif api_name == "TMATMUL":
            self._validate_matmul(parameters, source, base)
        elif api_name in {"TLOAD", "TSTORE"}:
            self._validate_transfer(parameters, source, base)

        if api_name in PARTIAL_SEMANTIC_APIS:
            return "partial"
        if require_profile:
            self.fail(source, base, f"{api_name} has no semantic checks; use --allow-unverified to override")
        return "structural_only"

    def _validate_transfer(
        self, parameters: dict[str, ParameterValue], source: Path, base: str
    ) -> None:
        dst = parameters.get("dst")
        src = parameters.get("src")
        if dst is None or src is None or dst.struct is None or src.struct is None:
            self.fail(source, base, "TLOAD/TSTORE requires dst and src resources")
        dst_dtype = self._dtype_field(dst.struct, source, f"{base}.parameters.dst")
        src_dtype = self._dtype_field(src.struct, source, f"{base}.parameters.src")
        if DTYPE_BYTES[dst_dtype] != DTYPE_BYTES[src_dtype]:
            self.fail(
                source,
                f"{base}.input_values.parameters.src.dtype",
                f"element size must match dst.dtype ({dst_dtype})",
            )

    def _require_compatible_tiles(
        self,
        values: list[ParameterValue],
        source: Path,
        base: str,
        include_dtype: bool,
    ) -> None:
        fields = ["rows", "cols", "valid_rows", "valid_cols"]
        if include_dtype:
            fields.insert(0, "dtype")
        reference = values[0]
        assert reference.struct is not None
        for parameter in values[1:]:
            assert parameter.struct is not None
            for field_name in fields:
                left = reference.struct.fields.get(field_name)
                right = parameter.struct.fields.get(field_name)
                if not isinstance(left, FieldValue) or not isinstance(right, FieldValue) or left.cpp != right.cpp:
                    self.fail(
                        source,
                        f"{base}.input_values.parameters.{parameter.name}.{field_name}",
                        f"must match {reference.name}.{field_name}",
                    )

    def _validate_matmul(
        self, parameters: dict[str, ParameterValue], source: Path, base: str
    ) -> None:
        required = [parameters.get(name) for name in ("cMatrix", "aMatrix", "bMatrix")]
        if any(item is None or item.struct is None for item in required):
            self.fail(source, base, "TMATMUL requires cMatrix, aMatrix, and bMatrix Tile resources")
        c_matrix, a_matrix, b_matrix = required
        assert c_matrix is not None and a_matrix is not None and b_matrix is not None
        assert c_matrix.struct is not None and a_matrix.struct is not None and b_matrix.struct is not None

        def integer(parameter: ParameterValue, field_name: str) -> int:
            assert parameter.struct is not None
            return self._integer_field(parameter.struct, field_name, source, f"{base}.parameters.{parameter.name}")

        relationships = [
            (integer(c_matrix, "rows"), integer(a_matrix, "rows"), "cMatrix.rows must equal aMatrix.rows"),
            (integer(c_matrix, "cols"), integer(b_matrix, "cols"), "cMatrix.cols must equal bMatrix.cols"),
            (integer(a_matrix, "cols"), integer(b_matrix, "rows"), "aMatrix.cols must equal bMatrix.rows"),
            (
                integer(c_matrix, "valid_rows"),
                integer(a_matrix, "valid_rows"),
                "cMatrix.valid_rows must equal aMatrix.valid_rows",
            ),
            (
                integer(c_matrix, "valid_cols"),
                integer(b_matrix, "valid_cols"),
                "cMatrix.valid_cols must equal bMatrix.valid_cols",
            ),
            (
                integer(a_matrix, "valid_cols"),
                integer(b_matrix, "valid_rows"),
                "aMatrix.valid_cols must equal bMatrix.valid_rows",
            ),
        ]
        for left, right, message in relationships:
            if left != right:
                self.fail(source, f"{base}.input_values.parameters", message)
        c_dtype = self._dtype_field(c_matrix.struct, source, base)
        a_dtype = self._dtype_field(a_matrix.struct, source, base)
        b_dtype = self._dtype_field(b_matrix.struct, source, base)
        allowed = {("float", "half", "half"), ("float", "bfloat16_t", "bfloat16_t")}
        if (c_dtype, a_dtype, b_dtype) not in allowed:
            self.fail(source, f"{base}.input_values.parameters", "unsupported TMATMUL dtype combination")

    @staticmethod
    def _normalized_input(
        namespace: str,
        api_name: str,
        signature_id: str,
        templates: dict[str, FieldValue],
        parameters: dict[str, ParameterValue],
        measurement: dict[str, Any],
    ) -> dict[str, Any]:
        del measurement

        def struct_value(value: StructValue) -> dict[str, Any]:
            fields: dict[str, Any] = {}
            for field_name, field_value in value.fields.items():
                fields[field_name] = (
                    struct_value(field_value)
                    if isinstance(field_value, StructValue)
                    else {"type_ref": field_value.type_ref, "value": field_value.value}
                )
            return {"type_ref": value.type_ref, "fields": fields}

        def init_value(value: dict[str, Any] | None) -> dict[str, Any] | None:
            if value is None:
                return None
            return {name: item for name, item in value.items() if name not in {"implicit", "case_format"}}

        normalized_parameters: dict[str, Any] = {}
        for name, parameter in parameters.items():
            item: dict[str, Any] = {"type_ref": parameter.type_ref}
            if parameter.struct is not None:
                item["value"] = struct_value(parameter.struct)
                item["init"] = init_value(parameter.init)
                if parameter.resource_id != name:
                    item["alias_of"] = parameter.resource_id
            else:
                item["value"] = parameter.value
            normalized_parameters[name] = item
        return {
            "namespace": namespace,
            "api": api_name,
            "signature_id": signature_id,
            "template_arguments": {name: value.value for name, value in templates.items()},
            "parameters": normalized_parameters,
        }

    def _resolve_named_scalars(
        self, descriptors: list[dict[str, Any]], inputs: dict[str, Any], source: Path, path: str
    ) -> dict[str, FieldValue]:
        known = {item["name"] for item in descriptors}
        self._reject_unknown(inputs, known, source, path)
        result: dict[str, FieldValue] = {}
        for descriptor in descriptors:
            name = descriptor["name"]
            item_path = json_path_key(path, name)
            if name in inputs:
                value = inputs[name]
            elif "default" in descriptor:
                value = descriptor["default"]
            else:
                self.fail(source, item_path, "required template parameter is missing")
            type_ref = self._single_ref(descriptor, source, item_path)
            if type_ref == "pto::DType":
                result[name] = self._resolve_dtype(value, source, item_path)
            else:
                result[name] = self._resolve_scalar(type_ref, value, source, item_path)
        return result

    def _resolve_parameter(
        self,
        descriptor: dict[str, Any],
        value: Any,
        source: Path,
        path: str,
        resolved_parameters: dict[str, ParameterValue],
        case_index: int,
    ) -> ParameterValue:
        refs = descriptor.get("type_refs") or ([descriptor["type_ref"]] if "type_ref" in descriptor else [])
        if not refs:
            self.fail(source, path, "schema parameter has no type reference")
        type_ref = self._select_type_ref(refs, value, source, path)
        if type_ref not in self.types and type_ref not in self.enums and "." in type_ref:
            root, *field_path = type_ref.split(".")
            parameter = resolved_parameters.get(root)
            if parameter is None or parameter.struct is None:
                self.fail(source, path, f"dependent type reference {type_ref!r} cannot be resolved")
            dependent: FieldValue | StructValue = parameter.struct
            for field_name in field_path:
                if not isinstance(dependent, StructValue) or field_name not in dependent.fields:
                    self.fail(source, path, f"dependent type reference {type_ref!r} cannot be resolved")
                dependent = dependent.fields[field_name]
            if not isinstance(dependent, FieldValue) or dependent.type_ref != "pto::DType":
                self.fail(source, path, f"dependent type reference {type_ref!r} does not name a dtype")
            type_ref = str(dependent.value)

        if type_ref == "pto::Event":
            if not isinstance(value, list):
                self.fail(source, path, "events must be an array")
            if value:
                self.fail(source, path, "non-empty Event arguments are not supported")
            return ParameterValue(descriptor["name"], type_ref, "", omit_from_call=True, value=[])
        if type_ref.startswith("pto::comm::"):
            self.fail(source, path, "communication API types are not supported")
        if type_ref in UNSUPPORTED_TYPES:
            self.fail(source, path, f"{UNSUPPORTED_TYPES[type_ref]} is not supported")
        if type_ref in TILE_TYPES:
            struct = self._resolve_struct(type_ref, value, source, path)
            alias = f"Case{case_index}{cpp_identifier(descriptor['name'])}Type"
            tile_type_value = struct.fields["tile_type"]
            assert isinstance(tile_type_value, FieldValue)
            rows = self._integer_field(struct, "rows", source, path)
            cols = self._integer_field(struct, "cols", source, path)
            dtype = self._dtype_field(struct, source, path)
            return ParameterValue(
                descriptor["name"],
                type_ref,
                cpp_expr=f"case{case_index}{cpp_identifier(descriptor['name'])}",
                cpp_type=alias,
                struct=struct,
                tile_type=str(tile_type_value.value),
                tile_bytes=rows * cols * DTYPE_BYTES[dtype],
            )
        if type_ref == "pto::GlobalTensor":
            struct = self._resolve_struct(type_ref, value, source, path)
            alias = f"Case{case_index}{cpp_identifier(descriptor['name'])}Type"
            return ParameterValue(
                descriptor["name"],
                type_ref,
                cpp_expr=f"case{case_index}{cpp_identifier(descriptor['name'])}",
                cpp_type=alias,
                struct=struct,
                gm_bytes=self._global_bytes(struct, source, path),
            )
        if type_ref in PRIMITIVES or type_ref in self.enums:
            scalar = self._resolve_scalar(type_ref, value, source, path)
            return ParameterValue(descriptor["name"], type_ref, scalar.cpp, value=scalar.value)
        self.fail(source, path, f"type {type_ref} is not supported by the first generator version")
        raise AssertionError("unreachable")

    def _select_type_ref(self, refs: list[str], value: Any, source: Path, path: str) -> str:
        if len(refs) == 1:
            return refs[0]
        if (
            "pto::ConvTile" in refs
            and isinstance(value, dict)
            and ("buffer_size" in value or ("shape" in value and "rows" not in value))
        ):
            self.fail(source, path, "ConvTile is not supported")
        supported = [ref for ref in refs if ref not in UNSUPPORTED_TYPES]
        if isinstance(value, dict) and "rows" in value and "cols" in value and "pto::Tile" in supported:
            return "pto::Tile"
        if len(supported) == 1:
            return supported[0]
        self.fail(source, path, f"cannot select one supported type from {refs}")
        raise AssertionError("unreachable")

    def _resolve_struct(self, type_ref: str, value: Any, source: Path, path: str) -> StructValue:
        if not isinstance(value, dict):
            self.fail(source, path, f"{type_ref} value must be an object")
        definition = self.types[type_ref]
        fields = definition.get("fields", [])
        fixed_fields = definition.get("fixed_fields", [])
        allowed = {item["name"] for item in fields + fixed_fields}
        if type_ref == "pto::GlobalTensor" and "data" in value:
            self.fail(
                source,
                f"{path}.data",
                "GlobalTensor data pointers are allocated automatically and must not be stored",
            )
        self._reject_unknown(value, allowed, source, path)
        resolved: dict[str, FieldValue | StructValue] = {}
        constructor_args: list[str] = []
        for descriptor in fields:
            name = descriptor["name"]
            if type_ref == "pto::GlobalTensor" and name == "data":
                continue
            item_path = json_path_key(path, name)
            active = self._condition_matches(descriptor.get("when"), resolved)
            if not active:
                if name in value:
                    self.fail(source, item_path, "field is not applicable because its dependency is not active")
                continue
            if name in value:
                raw = value[name]
                schema_symbol = False
            elif "default" in descriptor:
                raw = self._expand_default(descriptor["default"], resolved)
                schema_symbol = True
            else:
                self.fail(source, item_path, "required field is missing")
            item_ref = self._single_ref(descriptor, source, item_path, allow_union=True)
            if item_ref == "pto::DType":
                field_value: FieldValue | StructValue = self._resolve_dtype(raw, source, item_path)
            elif item_ref in ("pto::Shape", "pto::Stride"):
                field_value = self._resolve_struct(item_ref, raw, source, item_path)
            else:
                field_value = self._resolve_scalar(
                    item_ref, raw, source, item_path, descriptor.get("type_refs"), allow_symbolic=schema_symbol
                )
            resolved[name] = field_value
            if descriptor.get("binding") == "constructor":
                if isinstance(field_value, StructValue):
                    constructor_args.append(self._struct_expression(field_value))
                else:
                    constructor_args.append(field_value.cpp)
        for descriptor in fixed_fields:
            item_path = json_path_key(path, descriptor["name"])
            fixed = self._resolve_scalar(
                self._single_ref(descriptor, source, item_path),
                descriptor["value"],
                source,
                item_path,
                allow_symbolic=True,
            )
            if descriptor["name"] in value:
                supplied = self._resolve_scalar(fixed.type_ref, value[descriptor["name"]], source, item_path)
                if supplied.cpp != fixed.cpp:
                    self.fail(source, item_path, f"must equal fixed value {fixed.cpp}")
            resolved[descriptor["name"]] = fixed
        return StructValue(type_ref, self._struct_cpp_type(type_ref, fields, resolved), resolved, constructor_args)

    def _struct_cpp_type(
        self, type_ref: str, descriptors: list[dict[str, Any]], resolved: dict[str, FieldValue | StructValue]
    ) -> str:
        template_args: list[str] = []
        for descriptor in descriptors:
            if descriptor.get("binding") != "template":
                continue
            item = resolved[descriptor["name"]]
            template_args.append(item.cpp if isinstance(item, FieldValue) else item.cpp_type)
        return f"{type_ref}<{', '.join(template_args)}>"

    @staticmethod
    def _struct_expression(value: StructValue) -> str:
        return struct_expression(value)

    def _condition_matches(self, condition: Any, resolved: dict[str, FieldValue | StructValue]) -> bool:
        if condition is None:
            return True
        dependency = resolved.get(condition["field"])
        if not isinstance(dependency, FieldValue):
            return False
        expected = condition["equals"]
        return dependency.cpp in {str(expected), str(expected).replace("pto::dynamic", "DYNAMIC")} or (
            dependency.value == -1 and expected in {"pto::dynamic", "DYNAMIC", -1}
        )

    @staticmethod
    def _expand_default(default: Any, resolved: dict[str, FieldValue | StructValue]) -> Any:
        if isinstance(default, str) and default in resolved:
            item = resolved[default]
            return item.value if isinstance(item, FieldValue) else default
        return default

    def _resolve_dtype(self, value: Any, source: Path, path: str) -> FieldValue:
        definition = self.types["pto::DType"]
        if not isinstance(value, str) or value not in definition.get("type_refs", []):
            self.fail(source, path, f"illegal dtype {value!r}")
        if value not in DTYPE_BYTES:
            self.fail(source, path, f"dtype {value} has no known storage size")
        return FieldValue(value, value, "pto::DType")

    def _resolve_scalar(
        self,
        type_ref: str,
        value: Any,
        source: Path,
        path: str,
        union_refs: list[str] | None = None,
        allow_symbolic: bool = False,
    ) -> FieldValue:
        if union_refs and "pto::dynamic" in union_refs and value in {"DYNAMIC", "pto::dynamic", -1}:
            return FieldValue(-1, "DYNAMIC", "pto::dynamic")
        if type_ref == "pto::dynamic":
            if value not in {"DYNAMIC", "pto::dynamic", -1}:
                self.fail(source, path, "must be DYNAMIC")
            return FieldValue(-1, "DYNAMIC", type_ref)
        if type_ref in self.enums:
            enum = self.enums[type_ref]
            for item in enum.get("values", []):
                if value in (item["name"], item["cpp_symbol"], item.get("value")) and not isinstance(value, bool):
                    return FieldValue(item["name"], item["cpp_symbol"], type_ref)
            self.fail(source, path, f"illegal {type_ref} enum value {value!r}")
        if type_ref == "bool":
            if not isinstance(value, bool):
                if allow_symbolic and isinstance(value, str):
                    return FieldValue(value, value, type_ref)
                self.fail(source, path, "must be a boolean")
        elif type_ref in PRIMITIVES:
            if type_ref in {"float", "half", "bfloat16_t"}:
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    self.fail(source, path, f"must be numeric for {type_ref}")
            elif not isinstance(value, int) or isinstance(value, bool):
                if allow_symbolic and isinstance(value, str):
                    return FieldValue(value, value, type_ref)
                self.fail(source, path, f"must be an integer for {type_ref}")
        else:
            # Schema-authored symbolic defaults such as TileConfig::fractalABSize.
            if isinstance(value, str):
                return FieldValue(value, value, type_ref)
            self.fail(source, path, f"unsupported scalar type {type_ref}")
        return FieldValue(value, cpp_literal(value, type_ref), type_ref)

    def _global_bytes(self, value: StructValue, source: Path, path: str) -> int:
        dtype = self._dtype_field(value, source, path)
        shape = value.fields.get("shape")
        stride = value.fields.get("stride")
        assert isinstance(shape, StructValue) and isinstance(stride, StructValue)
        shape_values = [self._dimension_value(shape, index, source, f"{path}.shape") for index in range(1, 6)]
        stride_values = [self._dimension_value(stride, index, source, f"{path}.stride") for index in range(1, 6)]
        if any(item <= 0 for item in shape_values) or any(item <= 0 for item in stride_values):
            self.fail(source, path, "GlobalTensor shape and stride values must be positive")
        elements = 1 + sum((dimension - 1) * step for dimension, step in zip(shape_values, stride_values))
        return elements * DTYPE_BYTES[dtype]

    def _dimension_value(self, value: StructValue, index: int, source: Path, path: str) -> int:
        dimension = value.fields[f"n{index}"]
        assert isinstance(dimension, FieldValue)
        if dimension.value != -1:
            if not isinstance(dimension.value, int):
                self.fail(source, f"{path}.n{index}", "dimension must resolve to an integer")
            return dimension.value
        runtime = value.fields.get(f"runtime_n{index}")
        if not isinstance(runtime, FieldValue) or not isinstance(runtime.value, int):
            self.fail(source, f"{path}.runtime_n{index}", "dynamic dimension requires an integer runtime value")
        return runtime.value

    @staticmethod
    def _dtype_field(value: StructValue, source: Path, path: str) -> str:
        return dtype_field(value, source, path)

    @staticmethod
    def _integer_field(value: StructValue, name: str, source: Path, path: str) -> int:
        return integer_field(value, name, source, path)

    def _architecture(self, parameters: dict[str, ParameterValue], source: Path, path: str) -> str:
        locations = {item.tile_type for item in parameters.values() if item.tile_type is not None}
        unsupported = locations - {"Vec", "Mat", "Left", "Right", "Acc"}
        if unsupported:
            self.fail(source, path, f"unsupported TileType values: {sorted(unsupported)}")
        uses_vec = "Vec" in locations
        uses_cube = bool(locations & {"Mat", "Left", "Right", "Acc"})
        if uses_vec and uses_cube:
            return "mix"
        if uses_cube:
            return "cube"
        return "vec"

    def _validate_call_template_arguments(
        self,
        overload: dict[str, Any],
        templates: dict[str, FieldValue],
        parameters: dict[str, ParameterValue],
        source: Path,
        base: str,
    ) -> None:
        for index, item in enumerate(overload.get("call_template_arguments", [])):
            path = f"{base}.schema.call_template_arguments[{index}]"
            if not isinstance(item, dict) or set(item) != {"kind", "parameter"}:
                self.fail(source, path, "must contain exactly kind and parameter")
            kind = item["kind"]
            name = item["parameter"]
            if kind == "parameter_type":
                if name not in parameters or parameters[name].cpp_type is None:
                    self.fail(source, path, f"unknown or non-typed runtime parameter {name!r}")
            elif kind == "template_value":
                if name not in templates:
                    self.fail(source, path, f"unknown template parameter {name!r}")
            else:
                self.fail(source, path, f"unsupported kind {kind!r}")

    @staticmethod
    def _has_ref(descriptor: dict[str, Any], type_ref: str) -> bool:
        return type_ref == descriptor.get("type_ref") or type_ref in descriptor.get("type_refs", [])

    def _single_ref(
        self, descriptor: dict[str, Any], source: Path, path: str, allow_union: bool = False
    ) -> str:
        refs = descriptor.get("type_refs") or ([descriptor["type_ref"]] if "type_ref" in descriptor else [])
        if not refs:
            self.fail(source, path, "schema item has no type reference")
        if len(refs) > 1 and not allow_union:
            self.fail(source, path, f"ambiguous type references {refs}")
        if len(refs) > 1:
            non_dynamic = [ref for ref in refs if ref != "pto::dynamic"]
            return non_dynamic[0]
        return refs[0]

    def _reject_unknown(self, value: dict[str, Any], allowed: set[str], source: Path, path: str) -> None:
        unknown = sorted(set(value) - allowed)
        if unknown:
            self.fail(source, json_path_key(path, unknown[0]), "unknown field")


def load_cases(schema_path: Path, cases_path: Path, allow_unverified: bool = False) -> list[ResolvedCase]:
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise GenerationError(schema_path, "$", str(error)) from error
    resolver = SchemaResolver(schema, schema_path, allow_unverified=allow_unverified)
    if not cases_path.is_dir():
        raise GenerationError(cases_path, "$", "case directory does not exist")
    case_files = sorted(cases_path.glob("*.json"))
    if not case_files:
        raise GenerationError(cases_path, "$", "no case JSON files found")
    result: list[ResolvedCase] = []
    for case_file in case_files:
        try:
            document = json.loads(case_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise GenerationError(case_file, "$", str(error)) from error
        result.extend(resolver.resolve_document(case_file, document, len(result)))
    seen: dict[str, ResolvedCase] = {}
    for case in result:
        previous = seen.get(case.case_id)
        if previous is not None:
            raise GenerationError(
                case.source,
                f"$.cases[{case.source_case_index}]",
                f"duplicates semantic case {previous.source}:$.cases[{previous.source_case_index}]",
            )
        seen[case.case_id] = case
    return result
