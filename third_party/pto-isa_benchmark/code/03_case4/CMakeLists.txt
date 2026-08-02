# --------------------------------------------------------------------------------
# Copyright (c) 2025 Huawei Technologies Co., Ltd.
# ...
# --------------------------------------------------------------------------------

cmake_minimum_required(VERSION 3.16)
project(my_single_test)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin)
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/lib)

# ---------- 环境检查 ----------
if(NOT DEFINED ENV{ASCEND_HOME_PATH})
    message(FATAL_ERROR "Cannot find ASCEND_HOME_PATH, please run set_env.sh.")
else()
    set(ASCEND_HOME_PATH $ENV{ASCEND_HOME_PATH})
endif()
set(ASCEND_DRIVER_PATH /usr/local/Ascend/driver)

# ---------- 编译器 ----------
set(CMAKE_COMPILER bisheng)
set(CMAKE_C_COMPILER ${CMAKE_COMPILER})
set(CMAKE_CXX_COMPILER ${CMAKE_COMPILER})

# ---------- 全局编译/链接选项 ----------
add_compile_options(
    -D_FORTIFY_SOURCE=2
    -O2
    -Wno-macro-redefined -Wno-ignored-attributes
    -fstack-protector-strong
)
add_link_options(
    -s
    -Wl,-z,relro
    -Wl,-z,now
)

# ---------- CCE 编译选项（设备端） ----------
set(CMAKE_CCE_COMPILE_OPTIONS
    -xcce
    -Xhost-start -Xhost-end
    "SHELL:-mllvm -cce-aicore-stack-size=0x8000"
    "SHELL:-mllvm -cce-aicore-function-stack-size=0x8000"
    "SHELL:-mllvm -cce-aicore-record-overflow=true"
    "SHELL:-mllvm -cce-aicore-addr-transform"
    "SHELL:-mllvm -cce-aicore-dcci-insert-for-scalar=false"
)

# ---------- 主机端编译选项（包含标准头） ----------
set(CMAKE_CPP_COMPILE_OPTIONS
    -xc++
    "SHELL:-include stdint.h"
    "SHELL:-include stddef.h"
)

# ---------- 调试模式 ----------
if(DEBUG_MODE)
    message(STATUS "Debug Mode Enabled, Add Debug Options")
    add_compile_definitions(_DEBUG)
    set(CMAKE_CCE_COMPILE_OPTIONS "${CMAKE_CCE_COMPILE_OPTIONS} --cce-enable-print")
endif()

# ---------- pto-isa头文件路径 ----------
include_directories(
    /home/chao/pto-isa/include
    ${ASCEND_HOME_PATH}/include
    ${ASCEND_DRIVER_PATH}/kernel/inc
)

# ---------- 精度宏 ----------
if (DEFINED ENV{ACCURATE_RSQRT})
    add_compile_definitions(ACCURATE_RSQRT)
endif ()
if (DEFINED ENV{ACCURATE_RECIP})
    add_compile_definitions(ACCURATE_RECIP)
endif ()

# ========== 构建单个测试用例 ==========

# 可选：设置 kernel 架构（根据实际修改）
set(KERNEL_ARCH "dav-c220-vec" CACHE STRING "AI Core architecture (vec/cube/mix)")

# 1. 构建 kernel 共享库
add_library(my_kernel SHARED kernel.cpp)
target_compile_options(my_kernel PRIVATE
    ${CMAKE_CCE_COMPILE_OPTIONS}
    --cce-aicore-arch=${KERNEL_ARCH}
    -DMEMORY_BASE
    -std=c++17
)
target_include_directories(my_kernel PRIVATE
    ${ASCEND_HOME_PATH}/pkg_inc/
    ${ASCEND_HOME_PATH}/pkg_inc/profiling/
    ${ASCEND_HOME_PATH}/pkg_inc/runtime/runtime
)
target_link_options(my_kernel PRIVATE --cce-fatobj-link)

# 2. 构建主机可执行文件
add_executable(my_test main.cpp)
target_compile_options(my_test PRIVATE ${CMAKE_CPP_COMPILE_OPTIONS})

# 如果有公共代码目录（如 common），取消下面注释
# target_include_directories(my_test PRIVATE ${PROJECT_SOURCE_DIR}/common)

target_link_directories(my_test PUBLIC
    ${ASCEND_HOME_PATH}/lib64
    ${ASCEND_HOME_PATH}/simulator/${SOC_VERSION}/lib
    ${ASCEND_HOME_PATH}/tools/simulator/${SOC_VERSION}/lib
)

target_link_libraries(my_test PRIVATE
    my_kernel
    $<BUILD_INTERFACE:$<$<STREQUAL:${RUN_MODE},sim>:runtime_camodel>>
    $<BUILD_INTERFACE:$<$<STREQUAL:${RUN_MODE},npu>:runtime>>
    stdc++ ascendcl m tiling_api platform c_sec dl nnopbase pthread
    # 如果确实需要 GTest，但这里已移除；若 main 依赖 GTest，需手动添加
)

# 可选：设置可执行文件名称更友好
set_target_properties(my_test PROPERTIES OUTPUT_NAME "run_test")