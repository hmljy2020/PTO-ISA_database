# A2/A3 PTO-ISA Benchmark 工作流程

## 资产边界

```text
docs/database/
├── README.md
├── benchmark/                 # 核心 Python 源码和每 API 独立 recipe
├── commands/                  # CLI 入口
├── contracts/                 # 公开 JSON Schema
├── catalogs/                  # PTO API Catalog
├── sql/                       # PostgreSQL DDL
├── cases/                     # 正式 Case，唯一权威输入
├── tests/                     # 单元测试与 smoke test
├── docs/                      # 架构、流程和 review
│   └── review/
├── prompts/                   # Agent 角色约束
├── third_party/               # 固定版本的外部参考数据
└── .work/                     # 可删除并重新生成的产物
```

`catalogs/a2a3_api_catalog.json` 描述 C++ API、类型和参数，不是输入格式 Schema。
`contracts/benchmark_case.schema.json` 和 `contracts/benchmark_result.schema.json` 分别是 Case v2 与结果
JSONL record 的公开格式契约。`cases/` 是正式 Case 的唯一权威位置；迁移结果在审核接纳前只进入 `.work/`。

## 模块与单向流程

核心模块按以下方向依赖：

```text
contract + catalog -> cases -> plan -> codegen -> pipeline
                   cases + plan + codegen -> report -> pipeline
catalog + contract + cases + plan -> database
catalog + cases + plan -> migration
contract + catalog + explicit recipe -> recipe_codegen
```

- `contract.py`：Case/Result 外部格式校验与稳定内容摘要。
- `catalog.py`：Catalog 查询、类型引用和 overload 身份。
- `cases.py`：Case 解析、规范化、类型解析和语义校验。
- `plan.py`：Tile 地址、GM workspace 和 kernel 批次规划。
- `codegen.py`：C++、CMake、初始化数据和 manifest 渲染。
- `report.py`：generation-only capability report。
- `provenance.py`：文件、Case 集和源码树追溯摘要。
- `pipeline.py`：解析、规划、生成和报告的流程编排。
- `database.py`：Catalog、Case 和 Result 的 SQL 映射。
- `migration.py`：外部参考 YAML 到 Case v2 的迁移。
- `recipe_codegen.py`：筛选具有专属 recipe 的 Case v2 并生成独立源码。
- `recipes/<API>/`：该 API 自己的 `rule.py` 和 `kernel.cpp.in`，不使用指令族兜底。

`NormalizedCase` 只保存稳定语义身份，不保存 C++ 表达式、测量配置、Tile/GM 地址或 workspace。
`plan.make_batches()` 创建独立的 `PlannedCase`，不会回写解析结果。命令脚本只解析参数并调用公开流程；
数据库导入和迁移不加载生成器入口、不调用 resolver 私有方法，也不构造伪造的内部参数对象。

## Case 输入与身份

Case v2 的每个 case 必须提供非空 `name` 和 `args`；可省略 `namespace: pto`、0 号或唯一 overload、空模板
参数、空 Event 和 Tile 默认字段，并通过 `address`、`alias`、`like`、`init` 表达地址布局、in-place、共享
GlobalTensor 与确定性输入。初始化支持 constant、带 seed/range 的 random、sequence、有界 indices 和 mask。

生成器先使用公开 JSON Schema 验证 Case v2，再进入 resolver。`case_id` 只对解析后的 API signature、模板
参数、运行时语义值、alias 和初始化策略计算，不包含 case 顺序、名称、C++ 临时变量、内存地址或测量
策略。重复语义 case 会在生成前报错。

## 每 API 独立 recipe

新入口只接受 Case v2，并通过显式静态注册表查找每个 API 的专属规则：

```bash
python3 docs/database/commands/generate_recipes.py \
  --catalog docs/database/catalogs/a2a3_api_catalog.json \
  --cases docs/database/cases \
  --output docs/database/.work/recipe_generated
```

当前实现以下显式 signature：

- TADD overload 0：三输入 vector Tile。
- TCVT overload 2：`NeedSetCtrl` 模板布尔值、RoundMode 和 SaturationMode。
- TGATHER overload 2：显式 Tile 类型以及 MaskPattern/GatherAxis 模板参数顺序。
- TMATMUL overload 0：Left/Right/Acc cube Tile。
- TSTORE overload 4：GlobalTensor、Acc Tile，以及 C++ 调用所需的类型和枚举模板参数顺序。

三条复杂接口的可读 Case 放在 `tests/fixtures/recipe_cases/`，可以单独检查它们的筛选和源码：

```bash
python3 docs/database/commands/generate_recipes.py \
  --cases docs/database/tests/fixtures/recipe_cases \
  --output docs/database/.work/complex_recipe_generated
```

没有 recipe 的 Case 记录为 `missing_recipe`；API 已有 recipe 但 signature 尚未实现时记录为
`unsupported_signature`。两者都是正常筛选结果，不阻止其他 Case 生成，也不会回退旧通用生成器。非法
Case、未知 API/overload 或专属规则校验失败会终止本次生成，且不会写入部分新结果。

输出 `selection.json` 和 `sources/kernel_<api>_<index>.cpp`。其中 `supported` 只表示专属规则成功校验并
渲染源码，不代表源码已经编译或在 NPU 执行。每个已支持 API 直接维护自己的参数、dtype、shape、容量和
overload 规则；不创建没有实现的空 API 目录。

## 旧通用 benchmark 生成器

```bash
python3 docs/database/commands/generate_benchmark.py \
  --schema docs/database/catalogs/a2a3_api_catalog.json \
  --cases docs/database/cases \
  --output docs/database/.work/generated
```

不传路径参数时，命令使用上述项目内默认位置；路径基于脚本位置解析，不依赖调用者当前工作目录。

输出包含 `manifest.json`、`capabilities.json`、`CMakeLists.txt`、`main.cpp`、每个 kernel 的 `*_init.bin`，
以及按实际 TileType 分组的 `kernel_vec_*.cpp`、`kernel_cube_*.cpp` 或 `kernel_mix_*.cpp`。每个 kernel 默认
最多合并 32 个 case，可用 `--batch-size` 调整。每个 case 预留 5 次 warmup 和 20 次 `SYS_CNT` sample。

生成前会将 v1/v2 转换到统一 IR，展开类型别名、默认字段和依赖类型，并校验字段、枚举、valid shape、
地址容量及已建模 API 的跨参数约束。当前已实现的跨参数校验统一标记为 `partial`；完全没有语义检查的
Case v2 默认拒绝，可用 `--allow-unverified` 显式生成并在 manifest 标记为 `structural_only`。

`capabilities.json` 对每个 overload 分别记录 `cataloged`、`resolved`、`generated`、`compiled`、`executed`
和 `semantic_profile`。报告的 `coverage_claim` 为 `generation_only`；没有编译、执行证据时
`coverage_validated=false`。通信 API、TPipe、ConvTile、Tile 指针、异步 context、
MrgSortExecutedNumList 和非空 Event 仍明确标记为不支持。

## 运行结果契约

生成的 `run_benchmark` 会加载确定性初始化数据，在计时区外恢复 Tile 输入，将 ticks 从 device 拷回 host，
再输出 JSONL：

```bash
./run_benchmark \
  --output results.jsonl \
  --soc 910B3 \
  --run-mode npu \
  --device-id 0 \
  --cann-version unknown \
  --compiler-version unknown \
  --driver-version unknown
```

原始权威单位是 `sys_cnt_ticks`。只有提供 `--sys-cnt-hz` 后，数据库导入器才计算 `time_ns`。每条记录必须
独立满足 Result Schema；未知 record、未知字段、越界整数、非有限频率和重复 sample 均会在 SQL 生成前
被拒绝。生成端会转义全部 JSON 控制字符。

session 同时记录 commit、dirty 状态、包含 tracked diff 与未跟踪文件内容的源码状态摘要、Case 集摘要、
生成器与公开 contract 的组合摘要，以及 CANN、编译器和驱动版本。数据库还在导入时记录 importer 摘要。

## PostgreSQL 数据模型与导入

```text
API Catalog                    测试输入                 性能结果
catalog_snapshot              input_case              soc
type_definition                   │                    benchmark_session
type_field                        └── normalized_input benchmark_sample
enum_value                                             benchmark_summary
api
api_overload
api_parameter
```

定义表均由 `catalog_sha256` 定位，多个 Catalog snapshot 的关系定义可同时存在。输入层保存具体参数和稳定
语义身份；结果层保存源码、Catalog、工具链、设备、测量配置和 ticks；展示层禁止跨工具链混合汇总。

```bash
createdb pto_isa
psql -d pto_isa -v ON_ERROR_STOP=1 -f docs/database/sql/a2a3_benchmark.sql
python3 docs/database/commands/import_database.py --database pto_isa
python3 docs/database/commands/import_database.py \
  --database pto_isa \
  --results results.jsonl \
  --results-only
psql -d pto_isa -c "TABLE benchmark_summary;"
```

## 参考 Case 迁移

```bash
python3 docs/database/commands/migrate_reference_cases.py
```

迁移器读取固定版本的 `third_party/pto-isa_benchmark/data/stests`，将可表达项写入
`.work/reference_cases/`，并把全部迁移或阻塞状态写入 `.work/reference_migration_report.json`。正式 Case
不会被自动覆盖。回归测试要求 190 个源 case 全部记账、至少 94 个成功迁移，并保留 TADD、TLOAD、TMUL、
TSORT32 等代表性 API。

## 验证

```bash
python3 -m unittest discover -s docs/database/tests -v
bash docs/database/tests/smoke_test.sh
```

Python 格式校验依赖 `jsonschema`，参考迁移额外依赖 PyYAML。smoke test 的 PostgreSQL 集群和其他输出都
位于 `.work/`，可整体删除并重新生成。当前范围不执行 CCE/CANN 编译或 NPU benchmark。
