#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Public-interface and stage-boundary tests for the benchmark pipeline.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from docs.database.benchmark.catalog import Catalog, signature_id
from docs.database.benchmark.cases import NormalizedCase, ResolvedCase, load_cases
from docs.database.benchmark.plan import PlannedCase, make_batches


DATABASE_DIR = Path(__file__).resolve().parents[1]
SCHEMA_PATH = DATABASE_DIR / "catalogs" / "a2a3_api_catalog.json"


class ModuleBoundaryTest(unittest.TestCase):
    def test_project_assets_have_single_responsibility_directories(self) -> None:
        expected_directories = {
            ".work",
            "benchmark",
            "cases",
            "catalogs",
            "commands",
            "contracts",
            "docs",
            "prompts",
            "sql",
            "tests",
            "third_party",
        }
        actual_directories = {path.name for path in DATABASE_DIR.iterdir() if path.is_dir() and path.name != ".git"}

        self.assertEqual(actual_directories, expected_directories)
        self.assertEqual(
            {path.name for path in (DATABASE_DIR / "prompts").iterdir()},
            {"constructor.md", "reviewer.md"},
        )
        self.assertFalse((DATABASE_DIR / "third_party" / "pto-isa_benchmark" / ".git").exists())
        self.assertFalse((DATABASE_DIR / "generate_benchmark.py").exists())

    def test_command_entrypoints_do_not_depend_on_current_directory(self) -> None:
        commands = [
            "generate_benchmark.py",
            "generate_recipes.py",
            "import_database.py",
            "migrate_reference_cases.py",
        ]
        with tempfile.TemporaryDirectory() as directory:
            for command in commands:
                result = subprocess.run(
                    [sys.executable, DATABASE_DIR / "commands" / command, "--help"],
                    cwd=directory,
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_catalog_queries_have_stable_public_signature(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        catalog = Catalog(schema, SCHEMA_PATH)
        api = catalog.api("pto", "TADD")

        self.assertIsNotNone(api)
        assert api is not None
        overload = catalog.overload_by_index(api, 0)
        self.assertIsNotNone(overload)
        assert overload is not None
        self.assertEqual(catalog.signature(overload), signature_id("pto", "TADD", overload))

    def test_planning_does_not_modify_normalized_cases(self) -> None:
        normalized = load_cases(SCHEMA_PATH, DATABASE_DIR / "cases")
        before = json.dumps([case.normalized_input for case in normalized], sort_keys=True)

        batches = make_batches(normalized, 32)

        self.assertTrue(all(isinstance(case, ResolvedCase) for case in normalized))
        self.assertTrue(all(isinstance(case.normalized, NormalizedCase) for case in normalized))
        self.assertTrue(all(isinstance(case, PlannedCase) for batch in batches for case in batch.cases))
        self.assertEqual(json.dumps([case.normalized_input for case in normalized], sort_keys=True), before)
        for case in normalized:
            self.assertFalse(hasattr(case.normalized, "parameters"))
            self.assertFalse(hasattr(case.normalized, "measurement"))
            self.assertFalse(hasattr(case, "workspace_base"))
            self.assertFalse(hasattr(case, "workspace_size"))
            self.assertTrue(all(not hasattr(parameter, "tile_address") for parameter in case.parameters.values()))

    def test_storage_and_migration_do_not_depend_on_generator_entrypoint(self) -> None:
        database_source = (DATABASE_DIR / "benchmark" / "database.py").read_text(encoding="utf-8")
        migration_source = (DATABASE_DIR / "benchmark" / "migration.py").read_text(encoding="utf-8")

        self.assertNotIn("generate_benchmark", database_source + migration_source)
        self.assertNotIn("generator_core", database_source + migration_source)
        self.assertNotIn("importlib", migration_source)


if __name__ == "__main__":
    unittest.main()
