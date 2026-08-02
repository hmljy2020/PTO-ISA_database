# config.py
from pathlib import Path

# 获取 config.py 所在目录，作为项目根目录
BASE_DIR = Path(__file__).parent

# pto-isa头文件目录
PTO_DIR = Path('/home/chao/pto-isa/include')

# 输入输出路径
YAML_FILE = BASE_DIR/ '..' / 'data' / 'inputs.yaml'          # 测试用例配置文件
TEMPLATE_DIR = BASE_DIR/ '..' / 'templates'  # 模板目录
BASE_CODE_DIR = BASE_DIR/ '..' / 'code'                       # 生成的代码存放目录
RESULTS_DIR = BASE_DIR/ '..' / 'data'                          # 结果保存目录

# 历史数据库目录（按 SOC 版本分层）
#HISTORY_DIR = BASE_DIR/ '..' / 'history'                       # 相对路径
HISTORY_DIR = Path('/home/chao/pto-isa/pto-isa_benchmark/history')    # 绝对路径，这样在其他文件夹的测试结果会合并到主文件夹中

# 需要合并到历史数据库的输入文件对（YAML, CSV）
MERGE_PAIRS = [
    (YAML_FILE, RESULTS_DIR/'results.csv'),
    # 可根据需要添加更多对
]

# 编译运行参数
SOC_VERSION = "Ascend910B3"      # SOC 版本
RUN_MODE = "npu"                  # 运行模式：npu 或 cpu
AUTO_CLEANUP = True                # 是否自动清理临时文件