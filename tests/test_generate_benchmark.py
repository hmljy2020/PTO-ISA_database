#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Content-only tests for the JSON benchmark source generator.
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from docs.database.benchmark import catalog
from docs.database.benchmark.cases import GenerationError, SchemaResolver
from docs.database.benchmark.pipeline import generate


DATABASE_DIR = Path(__file__).resolve().parents[1]
SCHEMA_PATH = DATABASE_DIR / "catalogs" / "a2a3_api_catalog.json"


def tile(dtype: str = "float", rows: int = 8, cols: int = 8, tile_type: str = "Vec") -> dict:
    return {"tile_type": tile_type, "dtype": dtype, "rows": rows, "cols": cols}


def tadd_case(rows: int = 8, cols: int = 8) -> dict:
    return {
        "overload_index": 0,
        "input_values": {
            "template_parameters": {},
            "parameters": {
                "dst": tile(rows=rows, cols=cols),
                "src0": tile(rows=rows, cols=cols),
                "src1": tile(rows=rows, cols=cols),
                "events": [],
            },
        },
    }


def document(api: str, cases: list[dict], namespace: str = "pto") -> dict:
    return {"namespace": namespace, "api": api, "cases": cases}


class GeneratorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.cases = self.root / "cases"
        self.output = self.root / "output"
        self.cases.mkdir()

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def write_case(self, filename: str, value: dict) -> Path:
        path = self.cases / filename
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def generate(self, batch_size: int = 32) -> dict:
        return generate(SCHEMA_PATH, self.cases, self.output, batch_size)

    def assert_generation_error(self, expected: str) -> None:
        with self.assertRaises(GenerationError) as context:
            self.generate()
        self.assertIn(expected, str(context.exception))
        self.assertIn(str(next(self.cases.glob("*.json"))), str(context.exception))

    def test_two_vector_cases_share_kernel_and_reuse_addresses(self) -> None:
        self.write_case("TADD.json", document("TADD", [tadd_case(), tadd_case(4, 16)]))

        manifest = self.generate()

        self.assertEqual([item["architecture"] for item in manifest["kernels"]], ["dav-c220-vec"])
        self.assertEqual(len(manifest["kernels"][0]["cases"]), 2)
        source = (self.output / "kernel_vec_000.cpp").read_text(encoding="utf-8")
        self.assertIn("RunCase0", source)
        self.assertIn("RunCase1", source)
        self.assertEqual(source.count("TADD(case"), 4)
        self.assertEqual(source.count("TASSIGN<0>(case0Dst)"), 1)
        self.assertEqual(source.count("TASSIGN<0>(case1Dst)"), 1)
        self.assertIn("iteration < 5", source)
        self.assertIn("sample < 20", source)
        self.assertIn("SYS_CNT", source)
        self.assertIn("pipe_barrier(PIPE_ALL)", source)

    def test_defaults_aliases_and_architecture_groups(self) -> None:
        matmul = json.loads((DATABASE_DIR / "cases" / "TMATMUL.json").read_text(encoding="utf-8"))
        self.write_case("A_TADD.json", document("TADD", [tadd_case()]))
        self.write_case("B_TMATMUL.json", matmul)

        manifest = self.generate()

        self.assertEqual(
            [item["architecture"] for item in manifest["kernels"]], ["dav-c220-vec", "dav-c220-cube"]
        )
        vector_source = (self.output / "kernel_vec_000.cpp").read_text(encoding="utf-8")
        self.assertRegex(vector_source, r"BLayout::RowMajor,\s+8,\s+8,\s+SLayout::NoneBox")
        cube_source = (self.output / "kernel_cube_000.cpp").read_text(encoding="utf-8")
        self.assertIn("pto::TileAcc<float, 128, 128, 128, 128>", cube_source)
        self.assertIn("pto::TileLeft<half, 128, 256, 128, 256>", cube_source)
        self.assertIn("pto::TileRight<half, 256, 128, 256, 128>", cube_source)
        self.assertNotIn("TADD", cube_source)

    def test_batch_size_splits_same_architecture(self) -> None:
        self.write_case("TADD.json", document("TADD", [tadd_case(index + 1, 32) for index in range(33)]))

        manifest = self.generate()

        self.assertEqual([item["name"] for item in manifest["kernels"]], ["kernel_vec_000", "kernel_vec_001"])
        self.assertEqual([len(item["cases"]) for item in manifest["kernels"]], [32, 1])

    def test_explicit_template_argument_order_and_defaults(self) -> None:
        gather_case = {
            "overload_index": 2,
            "input_values": {
                "template_parameters": {"maskPattern": "P0101"},
                "parameters": {"dst": tile(), "src": tile(), "events": []},
            },
        }
        self.write_case("TGATHER.json", document("TGATHER", [gather_case]))

        self.generate()

        source = (self.output / "kernel_vec_000.cpp").read_text(encoding="utf-8")
        expected = (
            "TGATHER<Case0DstType, Case0SrcType, MaskPattern::P0101, "
            "GatherAxis::GATHER_ROW>(case0Dst, case0Src);"
        )
        self.assertEqual(source.count(expected), 2)

    def test_global_tensor_uses_aligned_workspace_offsets(self) -> None:
        shape = {"n1": 1, "n2": 1, "n3": 1, "n4": "DYNAMIC", "n5": 8, "runtime_n4": 8}
        stride = {"n1": 64, "n2": 64, "n3": 64, "n4": "DYNAMIC", "n5": 1, "runtime_n4": 8}
        tload_case = {
            "overload_index": 0,
            "input_values": {
                "template_parameters": {},
                "parameters": {
                    "dst": tile(rows=8, cols=8),
                    "src": {"dtype": "float", "shape": shape, "stride": stride},
                    "events": [],
                },
            },
        }
        self.write_case("TLOAD.json", document("TLOAD", [tload_case]))

        manifest = self.generate()

        generated_case = manifest["kernels"][0]["cases"][0]
        self.assertEqual(generated_case["gm_offsets"], {"src": {"offset": 0, "size": 256}})
        source = (self.output / "kernel_vec_000.cpp").read_text(encoding="utf-8")
        self.assertIn("pto::Shape<1, 1, 1, DYNAMIC, 8>(8)", source)
        self.assertIn("pto::Stride<64, 64, 64, DYNAMIC, 1>(8)", source)
        self.assertIn("reinterpret_cast<__gm__ float*>(workspace + 0)", source)

    def test_dependent_scalar_type_is_resolved(self) -> None:
        adds_case = {
            "overload_index": 0,
            "input_values": {
                "template_parameters": {},
                "parameters": {"dst": tile(), "src0": tile(), "scalar": 1.25, "events": []},
            },
        }
        self.write_case("TADDS.json", document("TADDS", [adds_case]))

        self.generate()

        source = (self.output / "kernel_vec_000.cpp").read_text(encoding="utf-8")
        self.assertIn("TADDS(case0Dst, case0Src0, 1.25f);", source)

    def test_missing_tile_type_reports_file_and_json_path(self) -> None:
        case = tadd_case()
        del case["input_values"]["parameters"]["dst"]["tile_type"]
        self.write_case("bad.json", document("TADD", [case]))

        self.assert_generation_error("$.cases[0].input_values.parameters.dst.tile_type: required field is missing")

    def test_unknown_parameter_is_rejected(self) -> None:
        case = tadd_case()
        case["input_values"]["parameters"]["mystery"] = 3
        self.write_case("bad.json", document("TADD", [case]))

        self.assert_generation_error("$.cases[0].input_values.parameters.mystery: unknown field")

    def test_illegal_enum_is_rejected(self) -> None:
        case = tadd_case()
        case["input_values"]["parameters"]["dst"]["base_layout"] = "Diagonal"
        self.write_case("bad.json", document("TADD", [case]))

        self.assert_generation_error("illegal pto::BLayout enum value 'Diagonal'")

    def test_non_empty_events_are_rejected(self) -> None:
        case = tadd_case()
        case["input_values"]["parameters"]["events"] = [{"event_id": 0}]
        self.write_case("bad.json", document("TADD", [case]))

        self.assert_generation_error("non-empty Event arguments are not supported")

    def test_tile_pointer_array_is_rejected_before_generation(self) -> None:
        quant_case = {
            "overload_index": 0,
            "input_values": {
                "template_parameters": {"quant_type": "INT8_SYM"},
                "parameters": {"dst": tile(), "src": tile(), "scale": tile(), "events": []},
            },
        }
        self.write_case("bad.json", document("TQUANT", [quant_case]))

        self.assert_generation_error("Tile pointer arrays is not supported")

    def test_communication_api_is_rejected(self) -> None:
        self.write_case("bad.json", document("TGATHER", [{}], namespace="pto::comm"))

        self.assert_generation_error("communication APIs are not supported")

    def test_fixed_alias_field_cannot_be_overridden(self) -> None:
        matmul = json.loads((DATABASE_DIR / "cases" / "TMATMUL.json").read_text(encoding="utf-8"))
        matmul["cases"][0]["input_values"]["parameters"]["aMatrix"]["tile_type"] = "Vec"
        self.write_case("bad.json", matmul)

        self.assert_generation_error("must equal fixed value TileType::Left")

    def test_mixed_tile_locations_select_unsuffixed_architecture(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        schema["apis"].append(
            {
                "namespace": "pto",
                "name": "TEST_MIX",
                "overloads": [
                    {
                        "overload_index": 0,
                        "template_parameters": [],
                        "parameters": [
                            {"position": 0, "name": "vec", "type_ref": "pto::Tile"},
                            {"position": 1, "name": "left", "type_ref": "pto::TileLeft"},
                        ],
                    }
                ],
            }
        )
        custom_schema = self.root / "schema.json"
        custom_schema.write_text(json.dumps(schema), encoding="utf-8")
        mixed = {
            "overload_index": 0,
            "input_values": {
                "template_parameters": {},
                "parameters": {
                    "vec": tile(),
                    "left": {"dtype": "half", "rows": 8, "cols": 16},
                },
            },
        }
        self.write_case("mix.json", document("TEST_MIX", [mixed]))

        manifest = generate(custom_schema, self.cases, self.output)

        self.assertEqual(manifest["kernels"][0]["architecture"], "dav-c220")
        cmake = (self.output / "CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn("--cce-aicore-arch=dav-c220 -DMEMORY_BASE", cmake)

    def test_case_v2_alias_explicit_address_and_initialization(self) -> None:
        resource = {
            "tile": {"memory": "vec", "dtype": "float", "shape": [8, 8]},
            "address": "0x0",
            "init": {"kind": "random", "range": [0.25, 2.0], "seed": 7},
        }
        case_v2 = {
            "format_version": 2,
            "api": "TADD",
            "cases": [
                {
                    "name": "f32_8x8_inplace",
                    "args": {
                        "dst": {"alias": "src0"},
                        "src0": resource,
                        "src1": {
                            "like": "src0",
                            "address": "0x2000",
                            "init": {"kind": "constant", "value": 2},
                        },
                    },
                }
            ],
        }
        self.write_case("TADD.json", case_v2)

        manifest = self.generate()

        generated_case = manifest["kernels"][0]["cases"][0]
        self.assertEqual(generated_case["case_format"], 2)
        self.assertEqual(generated_case["case_name"], "f32_8x8_inplace")
        self.assertEqual(generated_case["tile_addresses"], {"dst": 0, "src0": 0, "src1": 8192})
        self.assertRegex(generated_case["signature_id"], r"^sha256:[0-9a-f]{64}$")
        source = (self.output / "kernel_vec_000.cpp").read_text(encoding="utf-8")
        self.assertIn("TASSIGN<0>(case0Dst)", source)
        self.assertIn("TASSIGN<0>(case0Src0)", source)
        self.assertIn("TASSIGN<8192>(case0Src1)", source)
        self.assertIn("TLOAD(case0Dst, case0DstInit)", source)
        self.assertGreater((self.output / "kernel_vec_000_init.bin").stat().st_size, 0)

    def test_initialization_blob_is_deterministic_and_main_returns_ticks(self) -> None:
        self.write_case("TADD.json", document("TADD", [tadd_case()]))

        self.generate()
        first = (self.output / "kernel_vec_000_init.bin").read_bytes()
        self.generate()
        second = (self.output / "kernel_vec_000_init.bin").read_bytes()

        self.assertEqual(first, second)
        main = (self.output / "main.cpp").read_text(encoding="utf-8")
        self.assertIn("ACL_MEMCPY_DEVICE_TO_HOST", main)
        self.assertIn('\\"record_type\\":\\"session\\"', main)
        self.assertIn('\\"sys_cnt_ticks\\"', main)

    def test_invalid_valid_shape_and_incompatible_tadd_are_rejected(self) -> None:
        invalid = tadd_case()
        invalid["input_values"]["parameters"]["dst"]["valid_rows"] = 9
        self.write_case("bad.json", document("TADD", [invalid]))
        self.assert_generation_error("valid_rows: must not exceed rows")

        mismatch = tadd_case()
        mismatch["input_values"]["parameters"]["src1"]["dtype"] = "half"
        self.write_case("bad.json", document("TADD", [mismatch]))
        self.assert_generation_error("src1.dtype: must match dst.dtype")

    def test_unknown_dtype_template_is_rejected(self) -> None:
        set_quant = {
            "overload_index": 0,
            "input_values": {
                "template_parameters": {"OutType": "not_a_type"},
                "parameters": {"preQuantScalar": 1.0, "events": []},
            },
        }
        self.write_case("bad.json", document("SET_QUANT_SCALAR", [set_quant]))

        self.assert_generation_error("illegal dtype 'not_a_type'")

    def test_capability_report_distinguishes_generation_stages(self) -> None:
        self.write_case("TADD.json", document("TADD", [tadd_case()]))

        self.generate()

        report = json.loads((self.output / "capabilities.json").read_text(encoding="utf-8"))
        self.assertEqual(report["api_count"], 152)
        self.assertEqual(report["overload_count"], 247)
        tadd = next(item for item in report["overloads"] if item["api"] == "TADD")
        self.assertEqual(tadd["generated"], "passed")
        self.assertEqual(tadd["compiled"], "not_tested")
        communication = next(item for item in report["overloads"] if item["namespace"].startswith("pto::comm"))
        self.assertEqual(communication["resolved"], "unsupported")
        self.assertFalse(report["coverage_validated"])
        self.assertNotIn("complete", {item["semantic_profile"] for item in report["overloads"]})
        tand = [item for item in report["overloads"] if item["api"] == "TAND"]
        self.assertEqual([item["resolved"] for item in tand], ["passed", "passed"])

    def test_case_id_uses_only_stable_semantic_input(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        resolver = SchemaResolver(schema, SCHEMA_PATH)
        resource = {
            "tile": {"memory": "vec", "dtype": "float", "shape": [8, 8]},
            "init": {"kind": "constant", "value": 1},
        }
        first = {
            "format_version": 2,
            "api": "TADD",
            "cases": [
                {
                    "name": "first-name",
                    "measurement": {"reset_before_each": True},
                    "args": {
                        "dst": {"like": "src0", "address": "0x2000"},
                        "src0": resource,
                        "src1": {"like": "src0", "address": "0x4000"},
                    },
                }
            ],
        }
        second = copy.deepcopy(first)
        second["cases"][0]["name"] = "renamed"
        second["cases"][0]["measurement"]["reset_before_each"] = False
        second["cases"][0]["args"]["dst"]["address"] = "0x6000"
        second["cases"][0]["args"]["src1"]["address"] = "0x8000"

        first_case = resolver.resolve_document(Path("first.json"), first, 0)[0]
        second_case = resolver.resolve_document(Path("second.json"), second, 37)[0]

        self.assertEqual(first_case.case_id, second_case.case_id)
        normalized = json.dumps(first_case.normalized_input)
        self.assertNotIn("cpp_expr", normalized)
        self.assertNotIn("cpp_type", normalized)
        self.assertNotIn("address", normalized)
        self.assertNotIn("measurement", normalized)

    def test_duplicate_semantic_cases_are_rejected(self) -> None:
        self.write_case("TADD.json", document("TADD", [tadd_case(), tadd_case()]))

        self.assert_generation_error("duplicates semantic case")

    def test_signature_id_ignores_overload_order_and_models_type_groups(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        tand = next(item for item in schema["apis"] if item["name"] == "TAND")
        first, second = tand["overloads"]
        reordered = copy.deepcopy(first)
        reordered["overload_index"] = 99

        self.assertEqual(
            catalog.signature_id("pto", "TAND", first),
            catalog.signature_id("pto", "TAND", reordered),
        )
        self.assertNotEqual(
            catalog.signature_id("pto", "TAND", first),
            catalog.signature_id("pto", "TAND", second),
        )

    def test_case_v2_schema_and_output_initialization_are_strict(self) -> None:
        missing_name = {"format_version": 2, "api": "TADD", "cases": [{"args": {}}]}
        self.write_case("bad.json", missing_name)
        self.assert_generation_error("'name' is a required property")

        output_init = {
            "format_version": 2,
            "api": "TADD",
            "cases": [
                {
                    "name": "bad-output-init",
                    "args": {
                        "dst": {
                            "tile": {"memory": "vec", "dtype": "float", "shape": [8, 8]},
                            "init": {},
                        },
                        "src0": {"tile": {"memory": "vec", "dtype": "float", "shape": [8, 8]}},
                        "src1": {"tile": {"memory": "vec", "dtype": "float", "shape": [8, 8]}},
                    },
                }
            ],
        }
        self.write_case("bad.json", output_init)
        self.assert_generation_error("args.dst.init: 'kind' is a required property")

    def test_tload_rejects_mismatched_element_size(self) -> None:
        case = {
            "overload_index": 0,
            "input_values": {
                "template_parameters": {},
                "parameters": {
                    "dst": tile(dtype="float"),
                    "src": {
                        "dtype": "half",
                        "shape": {"n1": 1, "n2": 1, "n3": 1, "n4": 8, "n5": 8},
                        "stride": {"n1": 64, "n2": 64, "n3": 64, "n4": 8, "n5": 1},
                    },
                    "events": [],
                },
            },
        }
        self.write_case("bad.json", document("TLOAD", [case]))

        self.assert_generation_error("element size must match dst.dtype")


if __name__ == "__main__":
    unittest.main()
