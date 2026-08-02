"""
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.

Explicit registry of implemented PTO benchmark recipes.
"""

from .TADD import rule as tadd
from .TCVT import rule as tcvt
from .TGATHER import rule as tgather
from .TMATMUL import rule as tmatmul
from .TSTORE import rule as tstore


RECIPES = {
    (tadd.NAMESPACE, tadd.API): tadd,
    (tcvt.NAMESPACE, tcvt.API): tcvt,
    (tgather.NAMESPACE, tgather.API): tgather,
    (tmatmul.NAMESPACE, tmatmul.API): tmatmul,
    (tstore.NAMESPACE, tstore.API): tstore,
}
