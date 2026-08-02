/**
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.
*/

#include "acl/acl.h"
#include <iostream>

// 声明 kernel 的启动函数（通常由生成的头文件提供）
void LaunchKernel(uint8_t *foo, void *stream);

int main() {
    // 1. 初始化 AscendCL
    aclInit(nullptr);

    // 2. 设置设备
    aclrtSetDevice(1);

    // 3. 创建 stream
    aclrtStream stream = nullptr;
    aclrtCreateStream(&stream);

    // 4. 一定要传进去一个gm指针，否则kernel可能会直接被编译器裁剪掉
    size_t fooSize = 256;
    uint8_t *fooDevice;
    aclrtMalloc((void**)&fooDevice, fooSize, ACL_MEM_MALLOC_HUGE_FIRST);
    
    LaunchKernel( fooDevice, stream);

    // 5. 等待 kernel 执行完成
    aclrtSynchronizeStream(stream);
    // 6. 清理资源
    aclrtDestroyStream(stream);
    aclrtResetDevice(0);
    aclFinalize();

    std::cout << "Kernel finished successfully." << std::endl;
    return 0;
}