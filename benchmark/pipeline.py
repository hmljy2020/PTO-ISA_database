"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Orchestrate case resolution, execution planning, source rendering, and reporting.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import catalog, codegen, contract, provenance, report
from .cases import load_cases
from .plan import make_batches


def _generator_sha256() -> str:
    modules = [Path(module.__file__) for module in (catalog, codegen, contract, provenance, report)]
    modules.extend([Path(__file__), Path(__file__).with_name("cases.py"), Path(__file__).with_name("plan.py")])
    return contract.sha256_json(
        {
            "modules": {path.name: provenance.file_sha256(path) for path in modules},
            "case_schema": provenance.file_sha256(contract.CASE_SCHEMA_PATH),
            "result_schema": provenance.file_sha256(contract.RESULT_SCHEMA_PATH),
        }
    )


def generate(
    schema_path: Path,
    cases_path: Path,
    output_path: Path,
    batch_size: int = 32,
    allow_unverified: bool = False,
) -> dict[str, Any]:
    cases = load_cases(schema_path, cases_path, allow_unverified=allow_unverified)
    batches = make_batches(cases, batch_size)
    output_path.mkdir(parents=True, exist_ok=True)
    for stale in output_path.glob("kernel_*.cpp"):
        if re.fullmatch(r"kernel_(vec|cube|mix)_\d{3}\.cpp", stale.name):
            stale.unlink()
    for stale in output_path.glob("kernel_*_init.bin"):
        if re.fullmatch(r"kernel_(vec|cube|mix)_\d{3}_init\.bin", stale.name):
            stale.unlink()
    for batch in batches:
        (output_path / f"{batch.stem}.cpp").write_text(codegen.render_kernel(batch), encoding="utf-8")
        (output_path / f"{batch.stem}_init.bin").write_bytes(codegen.make_initialization_blob(batch))

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    schema_hash = contract.catalog_sha256(schema)
    source_details = provenance.source_provenance(schema_path.parent)
    generator_hash = _generator_sha256()
    case_set_hash = provenance.case_set_sha256(cases_path)
    ordered_cases = [case for batch in batches for case in batch.cases]
    (output_path / "main.cpp").write_text(
        codegen.render_main(batches, ordered_cases, schema_hash, source_details, generator_hash, case_set_hash),
        encoding="utf-8",
    )
    (output_path / "CMakeLists.txt").write_text(codegen.render_cmake(batches), encoding="utf-8")
    manifest = codegen.manifest_for(schema_path, cases_path, batches, batch_size)
    manifest["catalog_sha256"] = schema_hash
    manifest.update(source_details)
    manifest["generator_sha256"] = generator_hash
    manifest["case_set_sha256"] = case_set_hash
    manifest["case_contract_sha256"] = provenance.file_sha256(contract.CASE_SCHEMA_PATH)
    manifest["result_contract_sha256"] = provenance.file_sha256(contract.RESULT_SCHEMA_PATH)
    (output_path / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    capabilities = report.build_capability_report(schema, schema_path, cases)
    (output_path / "capabilities.json").write_text(
        json.dumps(capabilities, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest
