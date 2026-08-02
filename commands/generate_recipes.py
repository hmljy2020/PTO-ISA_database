#!/usr/bin/env python3
"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Command-line entry point for explicit per-API recipe generation.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


PROJECT_DIRECTORY = Path(__file__).resolve().parents[1]
if str(PROJECT_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIRECTORY))

from benchmark.recipe_codegen import generate_recipes  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate sources with explicit per-API PTO recipes.")
    parser.add_argument("--catalog", type=Path, default=PROJECT_DIRECTORY / "catalogs" / "a2a3_api_catalog.json")
    parser.add_argument("--cases", type=Path, default=PROJECT_DIRECTORY / "cases")
    parser.add_argument("--output", type=Path, default=PROJECT_DIRECTORY / ".work" / "recipe_generated")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = generate_recipes(args.catalog, args.cases, args.output)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(
        f"Selected {report['counts']['supported']} supported and "
        f"{report['counts']['unsupported']} unsupported cases at {args.output}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
