# PTO-ISA Benchmark Database

本目录维护 PTO A2/A3 API benchmark 的输入契约、Catalog、代码生成、结果导入和 PostgreSQL 数据模型。
当前生成流程只生成源码与初始化数据，不执行编译或 NPU benchmark。

## 目录导航

- `benchmark/`：按解析、规划、生成、报告和存储阶段拆分的核心 Python 源码。
- `commands/`：生成、迁移和数据库导入命令行入口。
- `contracts/`：Case 与 Result 的公开 JSON Schema。
- `catalogs/`：PTO API Catalog；这是 API 元数据，不是输入格式 Schema。
- `sql/`：PostgreSQL DDL。
- `cases/`：正式维护且具有唯一权威性的 benchmark Case。
- `tests/`：单元测试和 PostgreSQL smoke test。
- `docs/`：架构、工作流程和 review 记录。
- `prompts/`：Agent 角色和行为约束，不参与运行时流程。
- `third_party/`：有明确来源和版本的外部参考数据。
- `.work/`：可整体删除并重新生成的工作产物。

详细接口、流程和命令见 [工作流程](docs/workflow.md)，重构依据见
[schema codegen review](docs/review/schema_codegen_defects.md)。

## 快速开始

```bash
python3 docs/database/commands/generate_benchmark.py
python3 -m unittest discover -s docs/database/tests -v
bash docs/database/tests/smoke_test.sh
```

生成结果默认写入 `docs/database/.work/generated/`。
