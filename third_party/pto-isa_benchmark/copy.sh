#!/bin/bash

# 检查是否提供了参数
if [ -z "$1" ]; then
  echo "用法: $0 <filename>"
  exit 1
fi

# 复制文件
cp data/inputs.yaml "data/stests/$1.yaml"
cp data/results.csv "data/stests/$1.csv"

echo "已复制到 data/stests/$1.yaml 和 data/stests/$1.csv"