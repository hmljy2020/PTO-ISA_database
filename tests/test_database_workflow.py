#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Content-only tests for catalog/case/result import and reference migration.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from docs.database.benchmark import contract
from docs.database.benchmark.cases import load_cases
from docs.database.benchmark.database import build_case_sql, build_definition_sql, build_result_sql
from docs.database.benchmark.migration import migrate


DATABASE_DIR = Path(__file__).resolve().parents[1]
SCHEMA_PATH = DATABASE_DIR / "catalogs" / "a2a3_api_catalog.json"


class DatabaseWorkflowTest(unittest.TestCase):
    def test_definition_sql_retains_catalog_and_template_call_metadata(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

        statements, catalog_hash = build_definition_sql(schema)
        sql = "\n".join(statements)

        self.assertRegex(catalog_hash, r"^[0-9a-f]{64}$")
        self.assertIn("INSERT INTO catalog_snapshot", sql)
        self.assertIn("call_template_arguments", sql)
        self.assertIn("parameter_type", sql)
        self.assertEqual(sql.count("INSERT INTO api_overload "), 247)

    def test_case_and_result_sql_share_stable_case_id_and_ticks_unit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            statements, count = build_case_sql(SCHEMA_PATH, DATABASE_DIR / "cases")
            self.assertEqual(count, 2)
            case_sql = "\n".join(statements)
            case_id = load_cases(SCHEMA_PATH, DATABASE_DIR / "cases")[0].case_id
            self.assertIn(case_id, case_sql)
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            catalog_hash = contract.catalog_sha256(schema)
            result = root / "result.jsonl"
            records = [
                {
                    "record_type": "session",
                    "format_version": 1,
                    "catalog_sha256": catalog_hash,
                    "soc": "910B3",
                    "run_mode": "sim",
                    "device_id": 0,
                    "pto_revision": "test",
                    "pto_dirty": True,
                    "source_state_sha256": "1" * 64,
                    "case_set_sha256": "2" * 64,
                    "generator_sha256": "3" * 64,
                    "generator_version": 3,
                    "cann_version": "test",
                    "compiler_version": "test",
                    "driver_version": "test",
                    "warmup_count": 5,
                    "sample_count": 20,
                    "sys_cnt_hz": 1000000000,
                },
                {
                    "record_type": "sample",
                    "case_id": case_id,
                    "sample_index": 0,
                    "sys_cnt_ticks": 37,
                },
            ]
            result.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")

            result_statements, sample_count = build_result_sql(result, catalog_hash)
            result_sql = "\n".join(result_statements)

            self.assertEqual(sample_count, 1)
            self.assertIn("sys_cnt_ticks", result_sql)
            self.assertIn("37::numeric * 1000000000 / 1000000000::numeric", result_sql)
            self.assertIn(case_id, result_sql)

    def test_result_contract_rejects_sql_payload_and_unknown_records(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        catalog_hash = contract.catalog_sha256(schema)
        base_session = {
            "record_type": "session",
            "format_version": 1,
            "catalog_sha256": catalog_hash,
            "soc": "910B3",
            "run_mode": "sim",
            "device_id": 0,
            "pto_revision": "test",
            "pto_dirty": True,
            "source_state_sha256": "1" * 64,
            "case_set_sha256": "2" * 64,
            "generator_sha256": "3" * 64,
            "generator_version": 3,
            "cann_version": "test",
            "compiler_version": "test",
            "driver_version": "test",
            "warmup_count": 5,
            "sample_count": 20,
            "sys_cnt_hz": "1); DROP TABLE benchmark_sample; --",
        }
        sample = {"record_type": "sample", "case_id": "4" * 64, "sample_index": 0, "sys_cnt_ticks": 1}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.jsonl"
            path.write_text(json.dumps(base_session) + "\n" + json.dumps(sample) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                build_result_sql(path, catalog_hash)

            path.write_text(json.dumps({"record_type": "ignored"}) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                build_result_sql(path, catalog_hash)

    def test_reference_migration_accounts_for_every_yaml_case(self) -> None:
        source = DATABASE_DIR / "third_party" / "pto-isa_benchmark" / "data" / "stests"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = migrate(SCHEMA_PATH, source, root / "cases", root / "report.json")

            self.assertEqual(report["source_file_count"], 34)
            self.assertEqual(report["source_case_count"], 190)
            self.assertEqual(sum(report["counts"].values()), 190)
            self.assertGreaterEqual(report["counts"]["migrated"], 94)
            migrated_apis = {item["api"] for item in report["items"] if item["status"] == "migrated"}
            self.assertTrue({"TADD", "TLOAD", "TMUL", "TSORT32"}.issubset(migrated_apis))
            self.assertTrue(all(item["status"] in {"migrated", "blocked"} for item in report["items"]))
            self.assertTrue(all(item["reason"] for item in report["items"] if item["status"] == "blocked"))


if __name__ == "__main__":
    unittest.main()
