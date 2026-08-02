from pathlib import Path
import yaml
import subprocess
import shutil
from jinja2 import Environment, FileSystemLoader
import pandas as pd
import config

def load_yaml(yaml_path):
    """简洁的YAML文件读取函数"""
    return yaml.safe_load(Path(yaml_path).read_text(encoding='utf-8'))

def gen_code(data, template_dir, code_dir):
    """根据输入数据生成代码"""
    code_dir = Path(code_dir)
    code_dir.mkdir(parents=True, exist_ok=True)
    
    env = Environment(loader=FileSystemLoader(template_dir))
    
    for filename in ['kernel.cpp', 'main.cpp', 'CMakeLists.txt']:
        template = env.get_template(f'{filename[:-4]}_template.j2')
        content = template.render(data)
        output_path = code_dir / filename
        output_path.write_text(content)
        print(f"  Generated {output_path}")

def build(code_dir, soc_version="Ascend910B3", run_mode="npu"):
    """
    编译代码
    :param code_dir: 代码目录
    :param soc_version: SOC版本，如 Ascend910B3
    :param run_mode: 运行模式，npu 或 cpu
    """
    print(f"\n开始编译...")
    code_dir = Path(code_dir)
    build_dir = code_dir / "build"
    
    # 创建并进入build目录
    build_dir.mkdir(exist_ok=True)
    
    try:
        # cmake配置
        cmake_cmd = [
            "cmake",
            f"-DRUN_MODE={run_mode}",
            f"-DSOC_VERSION={soc_version}",
            ".."
        ]
        print(f"运行: {' '.join(cmake_cmd)}")
        subprocess.run(cmake_cmd, cwd=str(build_dir), check=True)
        
        # make编译
        make_cmd = ["make", "-j"]
        print(f"运行: {' '.join(make_cmd)}")
        subprocess.run(make_cmd, cwd=str(build_dir), check=True)
        
        print("编译成功！")
        return True
    except subprocess.CalledProcessError as e:
        print(f"编译失败: {e}")
        return False

def run_profiling(code_dir):
    """
    运行性能分析：依次执行 msprof 和 msprof op
    :param code_dir: 代码目录
    """
    print(f"\n开始性能分析...")
    build_dir = Path(code_dir) / "build"
    
    if not (build_dir / "bin/run_test").exists():
        print("错误: 可执行文件不存在，请先编译")
        return False
    
    try:
        # 1. 运行普通 msprof
        print("\n[1/1] 运行 msprof op ...")
        cmd2 = ["msprof", "op", "./bin/run_test"]
        print(f"运行: {' '.join(cmd2)}")
        subprocess.run(cmd2, cwd=str(build_dir), check=True)
        
        print("\n性能分析完成！")
        return True
    except subprocess.CalledProcessError as e:
        print(f"性能分析失败: {e}")
        return False

def extract_opprof_results(profs_dir, case_name="unknown"):
    """
    从 OPPROF* 目录中提取 PipeUtilization.csv 和 ResourceConflictRatio.csv 的性能数据，
    并将所有属性平铺为一行。
    :param profs_dir: 包含 OPPROF* 子目录的父目录（Path 对象或字符串）
    :param case_name: 操作名称
    :param results_dir: 结果保存目录，默认为 profs_dir
    :return: 单行的 DataFrame，列名为 case_name, 以及各来源的 total_cycles 和各组件的 cycles/ratio
    """
    print(f"\n开始提取 OPPROF 结果...")
    
    profs_dir = Path(profs_dir)
    opprof_dirs = list(profs_dir.glob("OPPROF*"))
    if not opprof_dirs:
        print("  错误: 未找到 OPPROF* 目录")
        return None
    
    # 使用最新的 OPPROF 目录
    opprof_dir = max(opprof_dirs, key=lambda p: p.stat().st_mtime)
    print(f"  使用 OPPROF 目录: {opprof_dir}")
    
    # 初始化一行数据
    row_data = {'case_name': case_name}
    
    # 1. 处理 PipeUtilization.csv
    pipe_csv = opprof_dir / "PipeUtilization.csv"
    if pipe_csv.exists():
        df_pipe = pd.read_csv(pipe_csv)
        print(f"  读取 PipeUtilization.csv，列: {list(df_pipe.columns)}")
        
        # 提取总的 cycles（如果存在）
        if 'aic_total_cycles' in df_pipe.columns:
            row_data['aic_total_cycles'] = df_pipe['aic_total_cycles'].iloc[0]
        if 'aiv_total_cycles' in df_pipe.columns:
            row_data['aiv_total_cycles'] = df_pipe['aiv_total_cycles'].iloc[0]
        
        # 定义 PipeUtilization 的组件映射
        pipe_components = [
            # cube 相关 - 保持原始列名格式
            ('aic_cube', 'aic_total_cycles', 'aic_cube_ratio'),
            ('aic_scalar', 'aic_total_cycles', 'aic_scalar_ratio'),
            ('aic_mte1', 'aic_total_cycles', 'aic_mte1_ratio'),
            ('aic_mte2', 'aic_total_cycles', 'aic_mte2_ratio'),
            ('aic_fixpipe', 'aic_total_cycles', 'aic_fixpipe_ratio'),
            # vec 相关 - 保持原始列名格式
            ('aiv_vec', 'aiv_total_cycles', 'aiv_vec_ratio'),
            ('aiv_scalar', 'aiv_total_cycles', 'aiv_scalar_ratio'),
            ('aiv_mte2', 'aiv_total_cycles', 'aiv_mte2_ratio'),
            ('aiv_mte3', 'aiv_total_cycles', 'aiv_mte3_ratio'),
        ]
        for comp_name, total_col, ratio_col in pipe_components:
            if total_col not in df_pipe.columns or ratio_col not in df_pipe.columns:
                continue
            total = df_pipe[total_col].iloc[0]
            ratio = df_pipe[ratio_col].iloc[0]
            cycles = total * ratio
            row_data[f'{comp_name}_cycles'] = cycles
            row_data[f'{comp_name}_ratio'] = ratio
    else:
        print("  警告: PipeUtilization.csv 不存在")
    
    # 2. 处理 ResourceConflictRatio.csv
    conflict_csv = opprof_dir / "ResourceConflictRatio.csv"
    if conflict_csv.exists():
        df_conflict = pd.read_csv(conflict_csv)
        print(f"  读取 ResourceConflictRatio.csv，列: {list(df_conflict.columns)}")
        
        # 定义 ResourceConflictRatio 的组件映射
        conflict_components = [
            ('aic_cube_wait', 'aic_total_cycles', 'aic_cube_wait_ratio'),
            ('aic_mte1_wait', 'aic_total_cycles', 'aic_mte1_wait_ratio'),
            ('aic_mte2_wait', 'aic_total_cycles', 'aic_mte2_wait_ratio'),
            ('aic_mte3_wait', 'aic_total_cycles', 'aic_mte3_wait_ratio'),
            ('aiv_vec_total_cflt', 'aiv_total_cycles', 'aiv_vec_total_cflt_ratio'),
            ('aiv_vec_bankgroup_cflt', 'aiv_total_cycles', 'aiv_vec_bankgroup_cflt_ratio'),
            ('aiv_vec_bank_cflt', 'aiv_total_cycles', 'aiv_vec_bank_cflt_ratio'),
            ('aiv_vec_resc_cflt', 'aiv_total_cycles', 'aiv_vec_resc_cflt_ratio'),
            ('aiv_vec_mte_cflt', 'aiv_total_cycles', 'aiv_vec_mte_cflt_ratio'),
            ('aiv_vec_wait', 'aiv_total_cycles', 'aiv_vec_wait_ratio'),
            ('aiv_mte1_wait', 'aiv_total_cycles', 'aiv_mte1_wait_ratio'),
            ('aiv_mte2_wait', 'aiv_total_cycles', 'aiv_mte2_wait_ratio'),
            ('aiv_mte3_wait', 'aiv_total_cycles', 'aiv_mte3_wait_ratio'),
        ]
        
        for comp_name, total_col, ratio_col in conflict_components:
            if total_col not in df_conflict.columns or ratio_col not in df_conflict.columns:
                continue
            total = df_conflict[total_col].iloc[0]
            ratio = df_conflict[ratio_col].iloc[0]
            cycles = total * ratio
            row_data[f'{comp_name}_cycles'] = cycles
            row_data[f'{comp_name}_ratio'] = ratio
    else:
        print("  警告: ResourceConflictRatio.csv 不存在")
    
    if len(row_data) == 1:  # 只有 case_name
        print("  警告: 未提取到任何数据")
        return None
    
    # 转换为单行 DataFrame
    result_df = pd.DataFrame([row_data])
    return result_df

def cleanup(code_dir, extent=1):
    """
    收尾清理：删除 src 目录
    :param code_dir: 代码目录
    """
    print(f"\n清理临时文件...")
    code_dir = Path(code_dir)
    build_dir = code_dir / 'build'

    def rm_dir(dir):
        if dir.exists():
            shutil.rmtree(dir)
            print(f"  已删除: {dir}")
        else:
            print(f"  {dir} 不存在，无需清理")

    if extent==0:
        rm_dir(code_dir)
    elif extent==1:
        rm_dir(build_dir)

    

def run_pipeline(case_data, template_dir, code_dir,
                 soc_version="Ascend910B3", run_mode="npu", 
                 auto_cleanup=True):
    """
    针对单个case的执行流水线：生成 -> 编译 -> 性能分析 -> 提取结果 -> 清理
    始终返回一个包含该case结果的DataFrame（成功或失败）。
    """
    case_name = case_data.get('case_name', 'unknown')
    
    print(f"\n{'='*40}")
    print(f"处理案例: {case_name}")
    print(f"代码目录: {code_dir}")
    print(f"{'='*40}")
    
    result_df = None  # 初始化结果变量
    
    try:
        # 1. 生成代码
        gen_code(case_data, template_dir, code_dir)
        
        # 2. 编译
        if not build(code_dir, soc_version, run_mode):
            raise Exception("编译失败")
        
        # 3. 性能分析
        if not run_profiling(code_dir):
            raise Exception("性能分析失败")
        
        # 4. 提取结果
        result_df = extract_opprof_results(code_dir/'build', case_name)
        if result_df is None:
            raise Exception("提取结果失败（无数据）")
        
        # 成功：添加 success 标志
        result_df['success'] = True
        
    except Exception as e:
        print(f"案例 {case_name} 失败: {e}")
        # 构造失败 DataFrame（至少包含标识和 success=False）
        result_df = pd.DataFrame([{
            'case_name': case_name,
            'success': False,
            'error_message': str(e)   # 可选，记录错误信息
        }])
    
    # 5. 清理（可选）
    if auto_cleanup:
        cleanup(code_dir)
    
    return result_df

if __name__ == "__main__":
    # 配置文件路径
    yaml_file = config.YAML_FILE
    template_dir = config.TEMPLATE_DIR
    base_code_dir = config.BASE_CODE_DIR
    results_dir = config.RESULTS_DIR
    SOC_VERSION = config.SOC_VERSION
    RUN_MODE = config.RUN_MODE
    AUTO_CLEANUP = config.AUTO_CLEANUP
    
    print("=" * 60)
    print("开始执行完整流水线")
    print("=" * 60)
    
    # 读取所有测试用例
    cases = load_yaml(yaml_file)
    print(f"读取到 {len(cases)} 个测试用例\n")
    
    all_results = []
    # 循环处理每个case
    for idx, case_data in enumerate(cases):
        case_name = case_data.get('case_name', f'case_{idx}')
        safe_name = "".join(c if c.isalnum() else "_" for c in case_name)
        code_dir = base_code_dir / f"{idx:02d}_{safe_name}"
        #code_dir = base_code_dir

        # 运行单个case的流水线
        result_df = run_pipeline(
            case_data=case_data,
            template_dir=template_dir,
            code_dir=code_dir,
            soc_version=SOC_VERSION,
            run_mode=RUN_MODE,
            auto_cleanup=AUTO_CLEANUP
        )
        all_results.append(result_df)

    if all_results:
        combined = pd.concat(all_results, ignore_index=True)
        combined.to_csv(results_dir / "results.csv", index=False)
        print(f"\n合并完成: {len(combined)}行")
    else:
        print("\n无结果")

    print("\n" + "=" * 60)
    print("所有案例处理完成！")
    print("=" * 60)