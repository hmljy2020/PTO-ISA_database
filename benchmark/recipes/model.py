"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Public result and error types for per-API benchmark recipes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


class RecipeError(ValueError):
    def __init__(self, source: Path | str, path: str, message: str):
        self.source = source
        self.path = path
        self.message = message
        super().__init__(f"{source}:{path}: {message}")


@dataclass(frozen=True)
class RecipeResult:
    architecture: str
    source: str
