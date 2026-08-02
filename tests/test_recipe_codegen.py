#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Tests for explicit per-API recipe selection and rendering.
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from docs.database.benchmark.recipe_codegen import generate_recipes
from docs.database.benchmark.recipes.model import RecipeError


DATABASE_DIR = Path(__file__).resolve().parents[1]
CATALOG_PATH = DATABASE_DIR / "catalogs" / "a2a3_api_catalog.json"
COMPLEX_CASES_PATH = DATABASE_DIR / "tests" / "fixtures" / "recipe_cases"


def tile(memory: str, dtype: str, rows: int, cols: int) -> dict:
    return {
        "tile": {
            "memory": memory,
            "dtype": dtype,
            "shape": [rows, cols],
            "valid_shape": [rows, cols],
        }
    }


def tadd_document() -> dict:
    return {
        "format_version": 2,
        "namespace": "pto",
        "api": "TADD",
        "cases": [
            {
                "name": "f32_8x8",
                "overload_index": 0,
                "args": {
                    "dst": tile("vec", "float", 8, 8),
                    "src0": tile("vec", "float", 8, 8),
                    "src1": tile("vec", "float", 8, 8),
                },
            }
        ],
    }


class RecipeCodegenTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.cases = self.root / "cases"
        self.output = self.root / "output"
        self.cases.mkdir()

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def write_case(self, name: str, document: dict) -> Path:
        path = self.cases / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_all_recipe_cases_are_supported_and_render_deterministically(self) -> None:
        for path in list((DATABASE_DIR / "cases").glob("*.json")) + list(COMPLEX_CASES_PATH.glob("*.json")):
            self.write_case(path.name, json.loads(path.read_text(encoding="utf-8")))

        first = generate_recipes(CATALOG_PATH, self.cases, self.output)
        first_report = (self.output / "selection.json").read_text(encoding="utf-8")
        first_sources = {
            path.name: path.read_text(encoding="utf-8") for path in (self.output / "sources").glob("*.cpp")
        }
        second = generate_recipes(CATALOG_PATH, self.cases, self.output)

        self.assertEqual(first["counts"], {"supported": 5, "unsupported": 0})
        self.assertEqual(second, first)
        self.assertEqual((self.output / "selection.json").read_text(encoding="utf-8"), first_report)
        self.assertEqual(
            {path.name: path.read_text(encoding="utf-8") for path in (self.output / "sources").glob("*.cpp")},
            first_sources,
        )
        tadd_source = (self.output / "sources" / "kernel_tadd_000.cpp").read_text(encoding="utf-8")
        tcvt_source = (self.output / "sources" / "kernel_tcvt_001.cpp").read_text(encoding="utf-8")
        gather_source = (self.output / "sources" / "kernel_tgather_002.cpp").read_text(encoding="utf-8")
        matmul_source = (self.output / "sources" / "kernel_tmatmul_003.cpp").read_text(encoding="utf-8")
        tstore_source = (self.output / "sources" / "kernel_tstore_004.cpp").read_text(encoding="utf-8")
        self.assertIn("TADD(dst, src0, src1);", tadd_source)
        self.assertIn("TCVT<true>(dst, src, RoundMode::CAST_RINT, SaturationMode::ON);", tcvt_source)
        self.assertIn(
            "TGATHER<DstTile, SrcTile, MaskPattern::P0101, GatherAxis::GATHER_ROW>(dst, src);",
            gather_source,
        )
        self.assertIn("TMATMUL(cMatrix, aMatrix, bMatrix);", matmul_source)
        self.assertIn(
            "TSTORE<SrcTile, DstGlobal, AtomicType::AtomicNone, ReluPreMode::NormalRelu>(dst, src);",
            tstore_source,
        )
        self.assertEqual(
            {entry["api"]: entry["architecture"] for entry in first["supported"]},
            {
                "TADD": "dav-c220-vec",
                "TCVT": "dav-c220-vec",
                "TGATHER": "dav-c220-vec",
                "TMATMUL": "dav-c220-cube",
                "TSTORE": "dav-c220-cube",
            },
        )

    def test_missing_recipe_is_reported_without_blocking_supported_cases(self) -> None:
        tadd_path = self.write_case("A_TADD.json", tadd_document())
        tload = {
            "format_version": 2,
            "namespace": "pto",
            "api": "TLOAD",
            "cases": [
                {
                    "name": "not-yet-supported",
                    "overload_index": 0,
                    "args": {
                        "dst": tile("vec", "float", 8, 8),
                        "src": {"global": {"dtype": "float", "shape": [8, 8]}},
                    },
                }
            ],
        }
        self.write_case("B_TLOAD.json", tload)

        report = generate_recipes(CATALOG_PATH, self.cases, self.output)

        self.assertEqual(report["counts"], {"supported": 1, "unsupported": 1})
        self.assertEqual(report["unsupported"][0]["reason_code"], "missing_recipe")
        self.assertTrue((self.output / "sources" / "kernel_tadd_000.cpp").exists())

        tadd_path.unlink()
        report = generate_recipes(CATALOG_PATH, self.cases, self.output)
        self.assertEqual(report["counts"], {"supported": 0, "unsupported": 1})
        self.assertEqual(list((self.output / "sources").glob("*.cpp")), [])

    def test_known_recipe_rejects_an_unimplemented_signature(self) -> None:
        matmul = json.loads((DATABASE_DIR / "cases" / "TMATMUL.json").read_text(encoding="utf-8"))
        matmul["cases"][0]["overload_index"] = 1
        matmul["cases"][0]["template_arguments"] = {"Phase": "P1"}
        self.write_case("TMATMUL.json", matmul)

        report = generate_recipes(CATALOG_PATH, self.cases, self.output)

        self.assertEqual(report["counts"], {"supported": 0, "unsupported": 1})
        self.assertEqual(report["unsupported"][0]["reason_code"], "unsupported_signature")
        self.assertEqual(list((self.output / "sources").glob("*.cpp")), [])

    def test_complex_recipe_reports_invalid_enum_at_case_path(self) -> None:
        tcvt = json.loads((COMPLEX_CASES_PATH / "TCVT.json").read_text(encoding="utf-8"))
        tcvt["cases"][0]["args"]["mode"] = "NOT_A_ROUND_MODE"
        self.write_case("TCVT.json", tcvt)

        with self.assertRaises(RecipeError) as context:
            generate_recipes(CATALOG_PATH, self.cases, self.output)

        self.assertIn("$.cases[0].args.mode", str(context.exception))
        self.assertIn("NOT_A_ROUND_MODE", str(context.exception))
        self.assertFalse(self.output.exists())

    def test_tstore_other_overloads_remain_explicitly_unsupported(self) -> None:
        tstore = json.loads((COMPLEX_CASES_PATH / "TSTORE.json").read_text(encoding="utf-8"))
        tstore["cases"][0]["overload_index"] = 0
        del tstore["cases"][0]["template_arguments"]
        self.write_case("TSTORE.json", tstore)

        report = generate_recipes(CATALOG_PATH, self.cases, self.output)

        self.assertEqual(report["counts"], {"supported": 0, "unsupported": 1})
        self.assertEqual(report["unsupported"][0]["reason_code"], "unsupported_signature")

    def test_v1_and_semantically_invalid_v2_cases_fail_before_writing(self) -> None:
        legacy = {
            "namespace": "pto",
            "api": "TADD",
            "cases": [{"overload_index": 0, "input_values": {}}],
        }
        path = self.write_case("TADD.json", legacy)
        with self.assertRaisesRegex(ValueError, "format_version"):
            generate_recipes(CATALOG_PATH, self.cases, self.output)
        self.assertFalse(self.output.exists())

        path.unlink()
        invalid = tadd_document()
        invalid["cases"][0]["args"]["src1"] = tile("vec", "float", 4, 16)
        self.write_case("TADD.json", invalid)
        with self.assertRaises(RecipeError) as context:
            generate_recipes(CATALOG_PATH, self.cases, self.output)
        self.assertIn("$.cases[0].args.src1.tile", str(context.exception))
        self.assertFalse(self.output.exists())

    def test_case_id_ignores_name_and_measurement(self) -> None:
        first = tadd_document()
        first["cases"][0]["measurement"] = {"reset_before_each": True}
        second = copy.deepcopy(first)
        second["cases"][0]["name"] = "renamed"
        first_path = self.write_case("TADD.json", first)

        first_report = generate_recipes(CATALOG_PATH, self.cases, self.output)
        first_id = first_report["supported"][0]["case_id"]
        first_path.write_text(json.dumps(second), encoding="utf-8")
        second_report = generate_recipes(CATALOG_PATH, self.cases, self.output)

        self.assertEqual(second_report["supported"][0]["case_id"], first_id)

    def test_new_generator_has_no_legacy_fallback(self) -> None:
        source = (DATABASE_DIR / "benchmark" / "recipe_codegen.py").read_text(encoding="utf-8")
        self.assertNotIn("from .cases", source)
        self.assertNotIn("pipeline", source)
        self.assertNotIn("allow_unverified", source)


if __name__ == "__main__":
    unittest.main()
