"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Content fingerprints and source-tree provenance for PTO benchmarks.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def case_set_sha256(case_directory: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(case_directory.glob("*.json")):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def source_provenance(start: Path) -> dict[str, Any]:
    try:
        root = Path(
            subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                cwd=start,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        tracked_diff = subprocess.run(
            ["git", "diff", "--binary", "HEAD"], cwd=root, check=True, capture_output=True
        ).stdout
        untracked_output = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard", "-z"],
            cwd=root,
            check=True,
            capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {
            "pto_revision": "unknown",
            "pto_dirty": True,
            "source_state_sha256": hashlib.sha256(b"unknown").hexdigest(),
        }
    digest = hashlib.sha256()
    digest.update(revision.encode("ascii"))
    digest.update(b"\0")
    digest.update(tracked_diff)
    for raw_name in sorted(item for item in untracked_output.split(b"\0") if item):
        digest.update(raw_name)
        digest.update(b"\0")
        path = root / raw_name.decode("utf-8", errors="surrogateescape")
        if path.is_file():
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return {
        "pto_revision": revision or "unknown",
        "pto_dirty": bool(status),
        "source_state_sha256": digest.hexdigest(),
    }
