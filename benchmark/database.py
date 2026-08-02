#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Import the PTO API catalog, benchmark cases, and JSONL measurements into PostgreSQL.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path
from typing import Any

from . import catalog, contract, provenance
from .cases import load_cases
from .plan import plan_case


def sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def jsonb_literal(value: Any) -> str:
    return sql_literal(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) + "::jsonb"


def nullable_literal(value: Any) -> str:
    return "NULL" if value is None else sql_literal(str(value))


def numeric_literal(value: int | float, field_name: str, positive: bool = False) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be numeric")
    if not math.isfinite(value) or (positive and value <= 0):
        qualifier = "finite and positive" if positive else "finite"
        raise ValueError(f"{field_name} must be {qualifier}")
    return str(value)


def type_key(type_ref: str) -> tuple[str, str]:
    if "::" not in type_ref:
        return "", type_ref
    namespace, name = type_ref.rsplit("::", 1)
    return namespace, name


def type_id_query(catalog_hash: str, namespace: str, name: str) -> str:
    return (
        "(SELECT type_id FROM type_definition WHERE catalog_sha256 = "
        f"{sql_literal(catalog_hash)} AND namespace = {sql_literal(namespace)} AND name = {sql_literal(name)})"
    )


def overload_id_query(catalog_hash: str, signature_id: str) -> str:
    return (
        "(SELECT api_overload.overload_id FROM api_overload JOIN api USING (api_id) WHERE "
        f"api.catalog_sha256 = {sql_literal(catalog_hash)} AND signature_id = {sql_literal(signature_id)})"
    )


def reference_values(
    catalog_hash: str, type_ref: str, known_types: set[tuple[str, str]]
) -> tuple[str, str]:
    namespace, name = type_key(type_ref)
    if (namespace, name) in known_types:
        return type_id_query(catalog_hash, namespace, name), "NULL"
    return "NULL", sql_literal(type_ref)


def add_reference(
    statements: list[str],
    table: str,
    owner_column: str,
    owner_query: str,
    ref_index: int,
    type_ref: str,
    known_types: set[tuple[str, str]],
    catalog_hash: str,
) -> None:
    referenced_type, dependent_ref = reference_values(catalog_hash, type_ref, known_types)
    statements.append(
        f"INSERT INTO {table} ({owner_column}, ref_index, referenced_type_id, dependent_ref) "
        f"VALUES ({owner_query}, {ref_index}, {referenced_type}, {dependent_ref});"
    )


def build_definition_sql(schema: dict[str, Any]) -> tuple[list[str], str]:
    statements: list[str] = []
    catalog_hash = contract.catalog_sha256(schema)
    statements.append(
        "INSERT INTO catalog_snapshot (catalog_sha256, catalog_json) VALUES "
        f"({sql_literal(catalog_hash)}, {jsonb_literal(schema)}) ON CONFLICT (catalog_sha256) DO NOTHING;"
    )
    type_items = schema["types"]
    enum_items = schema["enums"]
    known_types = {(item["namespace"], item["name"]) for item in type_items + enum_items}
    for item in type_items:
        statements.append(
            "INSERT INTO type_definition "
            "(catalog_sha256, namespace, name, kind, cpp_symbol, constant_value) VALUES "
            f"({sql_literal(catalog_hash)}, {sql_literal(item['namespace'])}, {sql_literal(item['name'])}, "
            f"{sql_literal(item['kind'])}, "
            f"{nullable_literal(item.get('cpp_symbol'))}, "
            f"{'NULL' if item.get('value') is None else jsonb_literal(item['value'])});"
        )
    for item in enum_items:
        statements.append(
            "INSERT INTO type_definition (catalog_sha256, namespace, name, kind) VALUES "
            f"({sql_literal(catalog_hash)}, {sql_literal(item['namespace'])}, {sql_literal(item['name'])}, 'enum');"
        )
    for item in type_items:
        owner = type_id_query(catalog_hash, item["namespace"], item["name"])
        for ref_index, type_ref in enumerate(catalog.descriptor_refs(item)):
            namespace, name = type_key(type_ref)
            statements.append(
                "INSERT INTO type_definition_ref (type_id, ref_index, referenced_type_id) VALUES "
                f"({owner}, {ref_index}, {type_id_query(catalog_hash, namespace, name)});"
            )
        for field_kind, json_key in (("field", "fields"), ("fixed", "fixed_fields")):
            for position, field in enumerate(item.get(json_key, [])):
                statements.append(
                    "INSERT INTO type_field "
                    "(type_id, field_kind, position, name, binding, default_value, fixed_value, when_condition, "
                    "is_variadic) VALUES "
                    f"({owner}, {sql_literal(field_kind)}, {position}, {sql_literal(field['name'])}, "
                    f"{nullable_literal(field.get('binding'))}, "
                    f"{'NULL' if field.get('default') is None else jsonb_literal(field['default'])}, "
                    f"{'NULL' if field.get('value') is None else jsonb_literal(field['value'])}, "
                    f"{'NULL' if field.get('when') is None else jsonb_literal(field['when'])}, "
                    f"{'TRUE' if field.get('variadic', False) else 'FALSE'});"
                )
                field_query = (
                    "(SELECT field_id FROM type_field WHERE type_id = "
                    f"{owner} AND field_kind = {sql_literal(field_kind)} AND position = {position})"
                )
                for ref_index, type_ref in enumerate(catalog.descriptor_refs(field)):
                    add_reference(
                        statements,
                        "type_field_type_ref",
                        "field_id",
                        field_query,
                        ref_index,
                        type_ref,
                        known_types,
                        catalog_hash,
                    )
    for item in enum_items:
        owner = type_id_query(catalog_hash, item["namespace"], item["name"])
        for position, value in enumerate(item["values"]):
            statements.append(
                "INSERT INTO enum_value (type_id, position, name, cpp_symbol, value) VALUES "
                f"({owner}, {position}, {sql_literal(value['name'])}, {sql_literal(value['cpp_symbol'])}, "
                f"{value['value']});"
            )
    for api in schema["apis"]:
        statements.append(
            "INSERT INTO api (catalog_sha256, namespace, name) VALUES "
            f"({sql_literal(catalog_hash)}, {sql_literal(api['namespace'])}, {sql_literal(api['name'])});"
        )
        for overload in api["overloads"]:
            signature_id = catalog.signature_id(api["namespace"], api["name"], overload)
            signature_json = catalog.signature_payload(api["namespace"], api["name"], overload)
            overload_query = overload_id_query(catalog_hash, signature_id)
            statements.append(
                "INSERT INTO api_overload "
                "(api_id, catalog_sha256, overload_index, signature_id, signature_json, "
                "call_template_arguments) VALUES "
                f"((SELECT api_id FROM api WHERE catalog_sha256 = {sql_literal(catalog_hash)} "
                f"AND namespace = {sql_literal(api['namespace'])} "
                f"AND name = {sql_literal(api['name'])}), {sql_literal(catalog_hash)}, "
                f"{overload['overload_index']}, "
                f"{sql_literal(signature_id)}, {jsonb_literal(signature_json)}, "
                f"{jsonb_literal(overload.get('call_template_arguments', []))});"
            )
            for parameter_kind, json_key in (("template", "template_parameters"), ("runtime", "parameters")):
                for fallback_position, parameter in enumerate(overload.get(json_key, [])):
                    position = parameter.get("position", fallback_position)
                    statements.append(
                        "INSERT INTO api_parameter "
                        "(overload_id, parameter_kind, position, name, default_value, is_variadic) VALUES "
                        f"({overload_query}, {sql_literal(parameter_kind)}, {position}, "
                        f"{sql_literal(parameter['name'])}, "
                        f"{'NULL' if parameter.get('default') is None else jsonb_literal(parameter['default'])}, "
                        f"{'TRUE' if parameter.get('variadic', False) else 'FALSE'});"
                    )
                    parameter_query = (
                        "(SELECT parameter_id FROM api_parameter WHERE overload_id = "
                        f"{overload_query} AND parameter_kind = {sql_literal(parameter_kind)} "
                        f"AND position = {position})"
                    )
                    for ref_index, type_ref in enumerate(catalog.descriptor_refs(parameter)):
                        add_reference(
                            statements,
                            "api_parameter_type_ref",
                            "parameter_id",
                            parameter_query,
                            ref_index,
                            type_ref,
                            known_types,
                            catalog_hash,
                        )
    return statements, catalog_hash


def build_case_sql(schema_path: Path, case_directory: Path) -> tuple[list[str], int]:
    statements: list[str] = []
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    catalog_hash = contract.catalog_sha256(schema)
    cases = load_cases(schema_path, case_directory, allow_unverified=True)
    for case in cases:
        plan_case(case)
        statements.append(
            "INSERT INTO input_case "
            "(catalog_sha256, overload_id, case_id, case_format, input_values, normalized_input, source_file, "
            "source_case_index) "
            f"VALUES ({sql_literal(catalog_hash)}, {overload_id_query(catalog_hash, case.signature_id)}, "
            f"{sql_literal(case.case_id)}, {case.case_format}, "
            f"{jsonb_literal(case.input_values)}, {jsonb_literal(case.normalized_input)}, "
            f"{sql_literal(str(case.source))}, {case.source_case_index}) "
            "ON CONFLICT (catalog_sha256, case_id) DO NOTHING;"
        )
    if not cases:
        raise ValueError(f"no cases found in {case_directory}")
    return statements, len(cases)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{line_number}: {error}") from error
        if not isinstance(value, dict):
            raise ValueError(f"{path}:{line_number}: record must be an object")
        records.append(value)
    return records


def build_result_sql(result_path: Path, expected_catalog_hash: str) -> tuple[list[str], int]:
    records = read_jsonl(result_path)
    session, samples = contract.validate_result_records(records, result_path)
    if session.get("catalog_sha256") != expected_catalog_hash:
        raise ValueError(f"{result_path}: catalog_sha256 does not match the imported catalog")
    soc = session["soc"]
    statements = [f"INSERT INTO soc (name) VALUES ({sql_literal(soc)}) ON CONFLICT (name) DO NOTHING;"]
    hz = session["sys_cnt_hz"]
    hz_sql = "NULL" if hz is None else numeric_literal(hz, "sys_cnt_hz", positive=True)
    importer_hash = provenance.file_sha256(Path(__file__))
    statements.append(
        "INSERT INTO benchmark_session "
        "(soc_id, pto_revision, pto_dirty, source_state_sha256, catalog_sha256, case_set_sha256, "
        "generator_sha256, importer_sha256, generator_version, run_mode, device_id, cann_version, compiler_version, "
        "driver_version, warmup_count, sample_count, sys_cnt_hz, environment) VALUES "
        f"((SELECT soc_id FROM soc WHERE name = {sql_literal(soc)}), "
        f"{sql_literal(session['pto_revision'])}, {'TRUE' if session['pto_dirty'] else 'FALSE'}, "
        f"{sql_literal(session['source_state_sha256'])}, {sql_literal(expected_catalog_hash)}, "
        f"{sql_literal(session['case_set_sha256'])}, {sql_literal(session['generator_sha256'])}, "
        f"{sql_literal(importer_hash)}, {session['generator_version']}, {sql_literal(session['run_mode'])}, "
        f"{session['device_id']}, "
        f"{sql_literal(session['cann_version'])}, {sql_literal(session['compiler_version'])}, "
        f"{sql_literal(session['driver_version'])}, {session['warmup_count']}, {session['sample_count']}, "
        f"{hz_sql}, {jsonb_literal(session.get('environment', {}))});"
    )
    session_id = "currval(pg_get_serial_sequence('benchmark_session', 'benchmark_session_id'))"
    for sample in samples:
        ticks = sample.get("sys_cnt_ticks")
        sample_index = sample.get("sample_index")
        case_id = sample.get("case_id")
        time_ns = "NULL" if hz is None else f"({ticks}::numeric * 1000000000 / {hz_sql}::numeric)"
        statements.append(
            "INSERT INTO benchmark_sample "
            "(benchmark_session_id, input_case_id, catalog_sha256, sample_index, sys_cnt_ticks, time_ns) VALUES "
            f"({session_id}, (SELECT input_case_id FROM input_case WHERE catalog_sha256 = "
            f"{sql_literal(expected_catalog_hash)} AND case_id = {sql_literal(case_id)}), "
            f"{sql_literal(expected_catalog_hash)}, "
            f"{sample_index}, {ticks}, {time_ns});"
        )
    return statements, len(samples)


def parse_args() -> argparse.Namespace:
    project_directory = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Import PTO benchmark definitions, cases, and results.")
    parser.add_argument("--database", required=True, help="psql database connection string or database name")
    parser.add_argument(
        "--schema", type=Path, default=project_directory / "catalogs" / "a2a3_api_catalog.json"
    )
    parser.add_argument("--cases", type=Path, default=project_directory / "cases")
    parser.add_argument("--results", type=Path, action="append", default=[])
    parser.add_argument(
        "--results-only",
        action="store_true",
        help="import JSONL results into an existing catalog/case database without reinserting definitions",
    )
    parser.add_argument("--psql", default="psql", help="path to the psql executable")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    if args.results_only and not args.results:
        raise ValueError("--results-only requires at least one --results file")
    if args.results_only:
        definitions = []
        case_statements = []
        case_count = 0
        catalog_hash = contract.catalog_sha256(schema)
    else:
        definitions, catalog_hash = build_definition_sql(schema)
        case_statements, case_count = build_case_sql(args.schema, args.cases)
    result_statements: list[str] = []
    sample_count = 0
    for result_path in args.results:
        statements, count = build_result_sql(result_path, catalog_hash)
        result_statements.extend(statements)
        sample_count += count
    sql = "\n".join(["BEGIN;", *definitions, *case_statements, *result_statements, "COMMIT;"])
    subprocess.run(
        [args.psql, "-X", "--quiet", "--set", "ON_ERROR_STOP=1", "--dbname", args.database],
        input=sql,
        text=True,
        check=True,
    )
    print(
        f"Imported {len(schema['apis'])} APIs, {case_count} input cases, and {sample_count} benchmark samples."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
