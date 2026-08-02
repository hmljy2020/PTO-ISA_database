#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Command-line entry point for PTO benchmark code generation.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


PROJECT_DIRECTORY = Path(__file__).resolve().parents[1]
if str(PROJECT_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIRECTORY))

from benchmark.cases import GenerationError  # noqa: E402
from benchmark.pipeline import generate  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate batched A2/A3 PTO benchmark C++ sources from JSON cases.")
    parser.add_argument("--schema", type=Path, default=PROJECT_DIRECTORY / "catalogs" / "a2a3_api_catalog.json")
    parser.add_argument("--cases", type=Path, default=PROJECT_DIRECTORY / "cases")
    parser.add_argument("--output", type=Path, default=PROJECT_DIRECTORY / ".work" / "generated")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument(
        "--allow-unverified",
        action="store_true",
        help="allow Case v2 generation for APIs without a complete semantic profile",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        manifest = generate(args.schema, args.cases, args.output, args.batch_size, args.allow_unverified)
    except GenerationError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"Generated {manifest['case_count']} cases in {len(manifest['kernels'])} kernels at {args.output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
