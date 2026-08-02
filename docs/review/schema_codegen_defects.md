# PTO-ISA Database 代码 Review 意见

## 结论

当前实现尚未达到 `goal.md` 规定的项目要求。主要阻断项不是代码风格，而是用例身份不稳定、结果导入
边界不安全、覆盖状态失真，以及 schema 与实际输入接口不一致。

在这些问题得到解决并建立编译、执行验证之前，当前 capability report 不能作为 PTO-ISA 测试覆盖能力
的有效证明。

## 严重缺陷

### P0：`case_id` 不是稳定的语义标识

**事实：** `case_id` 根据 `normalized_input` 计算，但其中包含 `cpp_expr`、`cpp_type` 等代码生成器内部
名称。两个内容完全相同的 TADD case，仅因位于数组中的索引不同，就会得到不同的 `case_id`。

**影响：** 调整用例顺序、插入新用例或改变生成方式都会改变用例身份。数据库无法可靠去重，历史测量
结果也不能稳定关联。

**相关位置：**

- `generate_benchmark.py:692`
- `generate_benchmark.py:911`
- `a2a3_api_input_schema.sql:122`

### P0：结果导入存在 SQL 注入

**事实：** `sys_cnt_hz` 没有经过数值类型校验，直接拼接进 session 和 sample SQL，最终整段 SQL 被交给
`psql` 执行。评审中已通过构造字符串类型的 `sys_cnt_hz` 复现额外 SQL 语句注入。

**影响：** 导入边界不能保证数据库的安全性和完整性，结果文件必须被隐式视为完全可信，接口约束不明确。

**相关位置：**

- `import_database.py:226`
- `import_database.py:249`
- `import_database.py:262`
- `import_database.py:307`

### P0：`semantic_profile=complete` 与实际校验能力不符

**事实：** TLOAD、TSTORE、TGATHER、TCMP、TSELS、TSORT32 等 API 被统一标记为完整 semantic profile，
但实际专用校验主要覆盖逐元素运算、TCVT 和 TMATMUL。

评审中构造的 TLOAD case 使用 `float` Tile 和 `half` GlobalTensor，生成器仍将其接受为 `profiled`；PTO
实现则明确要求两者元素大小一致。

**影响：** capability report 会把可能无法编译或不符合指令约束的输入标记为完整语义覆盖，报告状态具有
误导性。

**相关位置：**

- `generate_benchmark.py:137`
- `generate_benchmark.py:803`
- `generate_benchmark.py:2134`
- `include/pto/common/arch/memory/tload_common.hpp:300`

### P1：catalog 不能准确区分部分 C++ overload

**事实：** TAND、TOR 的部分 overload 在 catalog 中具有相同的模板参数、运行时参数和调用模板参数，
而实际 C++ 接口分别包含多类型模板和所有参数同类型模板。当前 `signature_id` 依赖可变的
`overload_index` 保持唯一。

**影响：** 生成的调用不能证明覆盖了指定 overload；头文件或 catalog 中 overload 顺序变化还会改变签名
身份。

**相关位置：**

- `generate_benchmark.py:288`
- `include/pto/common/pto_instr.hpp:152`
- `include/pto/common/pto_instr.hpp:427`

## 接口与职责问题

### P1：JSON Schema 与解析器形成两套不一致的输入接口

**事实：** `benchmark_case.schema.json` 要求每个 case 必须包含 `name` 和 `args`，解析器却允许两者缺失并
自动补默认值。`seed` 等字段也存在类似差异。生成器没有把该 JSON Schema 作为统一验证入口。

**影响：** 同一份输入可能被 JSON Schema 判定为非法，却被生成器接受。接口行为无法通过公开 schema
独立验证，文档、声明和实际行为不一致。

**相关位置：**

- `benchmark_case.schema.json:20`
- `benchmark_case.schema.json:128`
- `generate_benchmark.py:352`
- `generate_benchmark.py:797`

### P1：输出参数的 `init` 绕过验证并产生未受控异常

**事实：** 非读参数的 `init` 被原样保留，后续代码却无条件访问 `init["kind"]`。非法输出初始化配置会
产生 `KeyError` traceback，而不是包含输入路径的稳定错误。

**影响：** 错误没有在接口边界被及时发现，调用方不能依赖统一、可定位的错误格式。

**相关位置：**

- `generate_benchmark.py:742`
- `generate_benchmark.py:1658`

### P1：结果 JSONL 没有明确、完整的接口约束

**事实：** 导入端只验证每行是 JSON object，未知 `record_type` 被静默忽略。生成端的 JSON escape 只处理
反斜杠和双引号，没有处理换行和其他控制字符。

**影响：** 结果格式无法独立验证，错误记录可能被静默丢弃，合法 case 名称或环境信息也可能生成非法
JSONL。

**相关位置：**

- `import_database.py:211`
- `import_database.py:226`
- `generate_benchmark.py:1808`

### P1：生成结果缺少充分的可复现性信息

**事实：** `pto_revision` 只记录 `git rev-parse HEAD`，不记录 dirty/untracked 状态，也不记录生成器内容
身份。评审时整个 `docs/database` 目录在 PTO-ISA 仓库中处于未跟踪状态，但 manifest 仍会记录仓库 HEAD。

**影响：** 相同 revision 不能证明使用了相同 schema、生成器和导入逻辑，生成结果无法完整追溯和复现。

**相关位置：**

- `generate_benchmark.py:2046`
- `generate_benchmark.py:2212`

### P2：核心生成器职责过度集中

**事实：** `generate_benchmark.py` 共 2258 行、约 99 KiB，同时承担两版输入解析、类型解释、语义校验、
地址规划、数据初始化、C++ 渲染、覆盖统计和版本追踪。迁移器还直接调用生成器私有方法
`SchemaResolver._parameter_access`。

**判断：** 当前职责边界不清晰，修改一个环节需要理解大量无关实现，不满足独立理解、测试、替换和演进
的要求。

**相关位置：**

- `generate_benchmark.py`
- `migrate_reference_cases.py:123`

### P2：数据库 snapshot 与定义表的版本模型不一致

**事实：** 数据库允许保存多个 `catalog_snapshot`，benchmark session 也按 hash 引用 snapshot；但 API、
type 和 overload 定义表采用全局名称、index 或 signature 唯一约束，没有关联 snapshot。

**推断：** catalog 发生演进后，新旧定义难以同时存在，snapshot 只能保存原始 JSON，不能保证关系表能够
准确重建任一历史版本。

**相关位置：**

- `a2a3_api_input_schema.sql:13`
- `a2a3_api_input_schema.sql:80`
- `a2a3_api_input_schema.sql:85`
- `a2a3_api_input_schema.sql:135`

## 覆盖能力判断

| 层级 | 当前结果 | Review 判断 |
| --- | ---: | --- |
| Catalog | 152 API、247 overload | 描述数量较完整，但部分模板约束和 overload 身份不完整 |
| 最小输入解析/生成 | 195 overload 通过、52 不支持 | 只证明 resolver 和文本生成可运行，不证明源码合法 |
| 正式维护用例 | 2 个：TADD、TMATMUL | 不能代表 PTO-ISA 指令和输入空间 |
| 参考用例迁移 | 94/190 成功、96 阻塞 | 可转换率约 49.5%，大量既有输入尚未进入正式流程 |
| 编译覆盖 | 未验证 | 不能证明生成源码可由目标工具链接受 |
| 执行覆盖 | 未验证 | 不能证明 benchmark 可运行或测量结果有效 |

当前参考迁移测试只要求成功数和阻塞数都大于零。即使迁移结果退化到 1 个成功、189 个阻塞，测试仍然
可以通过，因此它不能作为迁移覆盖的回归门槛。

相关位置：

- `cases/TADD.json`
- `cases/TMATMUL.json`
- `tests/test_database_workflow.py:100`

## 验证记录

- `python3 -m unittest discover -s tests -v`：22 个测试通过。
- PostgreSQL 端到端 smoke test：通过；导入 152 API、247 overload、2 input case、1 session 和 1 sample。
- 参考用例迁移：190 个源用例中 94 个迁移成功、96 个阻塞。
- 默认 `python3 -m unittest -v`：发现 0 个测试，测试入口不直观。
- CCE/CANN 编译和 NPU 执行：当前环境未验证。
- Ruff：当前环境未安装，未完成 Python lint 验证。

## Review 要求

后续版本至少应满足以下项目要求：

- 用例身份只由稳定的语义输入决定，不受顺序、临时变量名或生成器内部结构影响。
- 所有外部输入均通过明确、一致、可独立验证的接口进入系统。
- capability 状态严格区分 catalog 收录、解析、生成、编译、执行和语义验证，不以低层级成功代替高层级
  覆盖。
- 标记为完整 semantic profile 的 API 必须具有与 PTO 指令约束一致且可验证的检查。
- 数据库导入必须保证类型、边界和事务内容均由受控接口决定。
- catalog、case、生成器、源码 revision、构建环境和测量结果之间能够完整追溯。
- 迁移和覆盖测试具有明确的数量与质量回归标准。
- 各环节职责和公开接口保持清晰；核心模块的代码量和依赖复杂度维持在人类可完整理解的范围内。

## 结构重构 Review 意见

### 结论

当前功能具有一定回归基础，本轮执行的 28 个单元测试全部通过；但项目尚未形成可以独立开发、测试和
替换的模块边界。主要问题不是目录命名，而是领域数据、生成逻辑、报告、数据库和迁移之间存在职责混合
与反向依赖。重构应保持现有行为，不增加新功能。

### P0：明确单向流程和环节接口

**事实：** `ResolvedCase` 同时包含原始输入、解析结果、语义状态、内存地址、测量配置和代码生成信息；
`make_batches` 还会直接修改其中的地址。规范化输入与后续执行计划没有清晰边界。

**判断：** 当前数据对象跨越多个阶段，任何一个阶段的修改都可能影响其他阶段，无法满足各环节独立理解、
测试和替换的要求。

**重构要求：** 项目应形成从 Catalog 与 Case 输入、接口校验与解析、规范化 Case、语义校验、Benchmark
执行计划、代码生成、编译执行到结果导入的单向流程。每个环节只依赖上一环节的公开结果，不反向修改
前序数据；规范化 Case 不包含代码生成和批次地址等实现细节；每个边界都具有明确的输入、输出和错误定义。

**相关位置：**

- `generate_benchmark.py:194`
- `generate_benchmark.py:1519`

### P0：按职责拆分生成器并消除内部接口依赖

**事实：** `generate_benchmark.py` 当前共 2368 行，集中承担输入解析、类型推导、语义校验、地址规划、
初始化、C++ 与 CMake 渲染、manifest、能力报告和文件写入。`import_database.py` 直接导入生成器并访问
`SchemaResolver` 内部方法；`migrate_reference_cases.py` 动态加载生成器并借用其内部数据结构；
`benchmark_contract.py` 同时包含外部格式契约、源码追溯和参数访问语义。

**判断：** 生成器已经成为其他环节的隐式公共模块，依赖方向由文件内部实现决定。仅移动或重命名文件
不会解决该问题。

**重构要求：** 至少应分离外部契约、Catalog 查询、Case 解析与语义校验、执行计划、代码生成、报告和
数据库映射等职责。命令行入口只负责参数解析和流程编排；迁移、存储和报告只能调用明确的公开接口，
不得访问私有方法、传递伪造的内部对象或通过生成器间接取得其他模块。职责拆分不得引入框架、额外功能
或不必要的抽象，总代码量和概念数量不应因重构显著增加。

**相关位置：**

- `generate_benchmark.py:270`
- `generate_benchmark.py:2205`
- `generate_benchmark.py:2287`
- `import_database.py:23`
- `import_database.py:171`
- `migrate_reference_cases.py:29`
- `migrate_reference_cases.py:123`
- `benchmark_contract.py:152`
- `benchmark_contract.py:206`

### P1：以公开接口和独立测试约束渐进式重构

**事实：** 当前测试通过动态加载脚本运行，并通过 `IMPORTER.generator` 访问生成器。大部分生成测试直接
围绕完整的 `generate` 入口组织，尚未证明解析、规划、生成、报告和存储可以独立验证。

**判断：** 现有测试能够保护部分整体行为，但不能保护模块接口，也不能阻止拆分后重新形成跨模块耦合。

**重构要求：** 重构前应固定现有 CLI、JSON、manifest、SQL 和错误行为；每个核心模块应通过公开接口进行
独立单元测试，相邻环节应有接口契约测试，并保留少量完整流程测试。测试不得依赖 `sys.path` 修改、动态
文件加载、私有成员或其他模块转出的内部对象。每完成一个模块迁移，应立即删除旧实现和临时兼容路径，
避免新旧结构长期并存。

**相关位置：**

- `tests/test_generate_benchmark.py:27`
- `tests/test_generate_benchmark.py:73`
- `tests/test_database_workflow.py:30`
- `tests/test_database_workflow.py:62`

## 文件架构 Review 意见

### 结论

`benchmark/` 已经开始按处理阶段拆分，但项目外层仍混放源码、命令入口、公开契约、Catalog、SQL、正式
输入、详细文档、Agent prompts、外部仓库和运行产物。首次接触项目的开发者无法仅根据目录判断文件的
职责、权威性和生命周期，当前文件架构尚未达到职责清晰、接口明确和便于分模块开发的要求。

### P0：按资产职责整理项目顶层目录

**事实：** 项目根目录同时存在 Python 包、三个命令脚本、JSON Schema、API catalog、SQL DDL、Case、
`Workflow.md`、`prompt/`、`reference/`、`tmp/` 和 `trash/`。其中 `a2a3_api_input_schema.json` 实际是 API
catalog，名称却容易被理解为输入格式 Schema；`prompt/` 同时保存角色定义和 review 结果。

**判断：** 当前组织方式以文件形成顺序为主，而不是以职责和生命周期为主。文件数量继续增长后，根目录
会成为新的耦合点，无法支持不同环节独立维护。

**重构要求：** 项目顶层应明确区分核心源码、命令入口、公开契约、Catalog、SQL、正式 Case、测试、详细
文档、Agent prompts、外部依赖和工作产物。建议采用以下逻辑结构，具体名称可以调整，但不得混合职责：

```text
database/
├── README.md               # 项目概览和快速入口
├── benchmark/              # Python 核心源码
├── commands/               # 命令行入口
├── contracts/              # Case、Result 等公开格式 Schema
├── catalogs/               # PTO API catalog
├── sql/                    # PostgreSQL DDL
├── cases/                  # 正式维护的测试输入
├── tests/                  # 自动化测试和必要 fixture
├── docs/                   # 项目详细说明
│   └── review/             # Review 目标和意见
├── prompts/                # Agent 角色和行为约束
├── third_party/            # 明确管理的外部依赖
└── .work/                  # 可删除的生成和运行产物
```

不得为了单个文件建立没有职责价值的目录。目录调整应减少歧义，不应增加框架、兼容层或额外功能。

### P0：严格分离 prompts、项目文档和 review 结果

**事实：** 当前 `prompt/` 包含 `constructor.md`、`reviewer.md` 和 `schema_codegen_defects.md`；前两者是 Agent
角色约束，后者是项目 review 结果。项目详细说明则由根目录的 `Workflow.md` 单独承担。

**判断：** Agent 输入、项目文档和审查产物具有不同读者、用途和生命周期，不应放在同一目录或散落在
根目录。

**重构要求：** `prompts/` 应继续作为项目外层独立目录，只保存角色定义和行为约束，不参与运行时代码、
生成流程或发布产物。`docs/` 应统一维护架构、工作流程、接口、数据含义和 review 等详细说明；review 意见
应归入 `docs/review/`。根目录 `README.md` 只提供项目定位、目录导航、快速开始和详细文档链接，不重复维护
完整说明。文档移动后，所有路径引用必须同步更新，不能保留两个权威副本。

### P0：隔离正式资产、外部依赖和可删除产物

**事实：** `tmp/` 当前约 67 MB，包含 PostgreSQL 数据目录、生成源码、迁移报告和多组重复迁移结果；
`reference/pto-isa_benchmark/` 是带有自身 `.git` 的完整外部仓库；项目根目录还存在 Python 缓存和用途不明
的 `trash/`。正式 Case 位于 `cases/`，迁移 Case 则分散在多个临时目录。

**判断：** 权威输入、外部来源和运行产物的所有权不明确。即使这些文件被 `.gitignore` 忽略，它们仍会
干扰项目阅读、工具扫描和开发者判断。

**重构要求：** 正式 Case 必须具有唯一权威位置；迁移输出在审核接纳前只能作为工作产物。所有可以重新
生成或安全删除的源码、数据、数据库实例、报告和验证副本必须进入同一个工作目录。外部参考项目必须被
明确认定为受版本管理的第三方依赖或最小测试 fixture，不得保留来源和版本不明确的嵌套 Git 工作区。
缓存、废弃文件和临时数据库不得出现在项目的逻辑结构中；忽略规则、文档描述和程序默认输出路径必须
保持一致。

### 验收标准

- 首次接触项目的开发者仅查看顶层目录和 `README.md`，即可判断每类文件的职责和权威位置。
- `prompts/` 只包含 Agent 角色与行为约束，`docs/` 包含项目详细说明和 review。
- 核心源码、外部契约、Catalog、SQL、正式输入和测试之间不存在目录职责重叠。
- 所有生成物集中在一个可整体删除并重新生成的工作目录中。
- 项目不包含来源不明的嵌套仓库、重复输出目录、缓存目录或永久 `trash/`。
- 文件移动后，标准测试、命令入口和文档链接保持有效，不依赖调用者当前工作目录。
