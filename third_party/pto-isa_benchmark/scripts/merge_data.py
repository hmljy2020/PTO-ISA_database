#!/usr/bin/env python3
"""
合并测试用例和测试结果到历史数据库，支持 SOC 版本分层存储。
所有配置均从 config.py 读取，包括：
    - HISTORY_DIR : 历史数据库根目录
    - SOC_VERSION : 当前 SOC 版本
    - MERGE_PAIRS : 待合并的 (YAML文件, CSV文件) 列表

历史数据将存储在 <HISTORY_DIR>/<SOC_VERSION>/<op_name>/ 目录下。
"""

import sys
from pathlib import Path
import yaml
import json
import pandas as pd
import hashlib
import shutil
import config  # 导入配置

def load_yaml(path):
    """加载 YAML 文件"""
    with open(path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)

def save_yaml(data, path):
    """保存 YAML 文件"""
    with open(path, 'w', encoding='utf-8') as f:
        yaml.dump(data, f, allow_unicode=True, indent=2, sort_keys=False)

def normalize_case(case, exclude_fields=None):
    """将用例规范化为可哈希字符串（用于生成 id）"""
    if exclude_fields is None:
        exclude_fields = {'test_name', 'tags', 'id'}
    
    def _clean(obj):
        if isinstance(obj, dict):
            new_dict = {}
            for k in sorted(obj.keys()):
                if k in exclude_fields:
                    continue
                val = _clean(obj[k])
                if val is not None:
                    new_dict[k] = val
            return new_dict
        elif isinstance(obj, list):
            return [_clean(item) for item in obj]
        else:
            return obj
    
    cleaned = _clean(case)
    return json.dumps(cleaned, sort_keys=True, separators=(',', ':'))

def generate_id(case):
    """根据用例内容生成唯一 id（MD5 哈希）"""
    content = normalize_case(case)
    return hashlib.md5(content.encode('utf-8')).hexdigest()

def ensure_id(case):
    """确保用例包含 id 字段，若缺失则自动生成"""
    if 'id' not in case or not case['id']:
        case['id'] = generate_id(case)
    return case['id']

def load_history_db(history_dir, soc_version):
    """
    加载指定 SOC 版本的历史数据库。
    返回: { op_name: {'inputs': [用例列表], 'results_df': DataFrame} }
    """
    history_dir = Path(history_dir)
    version_dir = history_dir / soc_version
    db = {}
    
    if not version_dir.exists():
        return db
    
    for op_dir in version_dir.iterdir():
        if not op_dir.is_dir():
            continue
        
        op_name = op_dir.name
        inputs_file = op_dir / "inputs.yaml"
        results_file = op_dir / "results.csv"
        
        inputs = []
        results_df = None
        
        if inputs_file.exists():
            inputs = load_yaml(inputs_file)
            if not isinstance(inputs, list):
                print(f"警告: {inputs_file} 不是列表格式，跳过")
                inputs = []
        
        if results_file.exists():
            try:
                results_df = pd.read_csv(results_file)
                # 确保 results 中有 soc_version 列（旧数据可能没有）
                if 'soc_version' not in results_df.columns:
                    results_df['soc_version'] = 'unknown'
            except Exception as e:
                print(f"警告: 读取 {results_file} 失败: {e}")
        
        db[op_name] = {
            'inputs': inputs,
            'results_df': results_df
        }
    
    return db

def save_history_db(db, history_dir, soc_version):
    """保存历史数据库到指定 SOC 版本目录"""
    history_dir = Path(history_dir)
    version_dir = history_dir / soc_version
    version_dir.mkdir(parents=True, exist_ok=True)
    
    for op_name, data in db.items():
        op_dir = version_dir / op_name
        op_dir.mkdir(exist_ok=True)
        
        # 保存 inputs
        if data['inputs']:
            save_yaml(data['inputs'], op_dir / "inputs.yaml")
        
        # 保存 results
        if data['results_df'] is not None and not data['results_df'].empty:
            data['results_df'].to_csv(op_dir / "results.csv", index=False)
        
        # 如果都为空，删除该 op 目录
        if not data['inputs'] and (data['results_df'] is None or data['results_df'].empty):
            if op_dir.exists():
                shutil.rmtree(op_dir)
                print(f"  删除空目录: {op_dir}")

def process_new_data(db, yaml_file, csv_file, soc_version):
    """
    处理一对新数据文件（YAML + CSV），合并到数据库。
    自动检测是否有 id 列和 success 列，结果行中加入 soc_version 列。
    """
    print(f"处理: {yaml_file.name} + {csv_file.name}")
    
    # 加载新数据
    new_inputs = load_yaml(yaml_file)
    if not isinstance(new_inputs, list):
        print(f"  错误: {yaml_file} 不是列表格式")
        return False
    
    try:
        new_results = pd.read_csv(csv_file)
    except Exception as e:
        print(f"  错误: 读取 {csv_file} 失败: {e}")
        return False
    
    # 初始行数检查
    if len(new_inputs) != len(new_results):
        print(f"  错误: YAML 初始行数 ({len(new_inputs)}) 与 CSV 初始行数 ({len(new_results)}) 不匹配")
        return False
    
    # 检测 success 列，过滤失败用例
    has_success_column = 'success' in new_results.columns
    if has_success_column:
        original_results = new_results.copy()
        success_mask = original_results['success'] == True
        new_results = original_results[success_mask].reset_index(drop=True)
        new_inputs = [new_inputs[i] for i in original_results[success_mask].index]
        print(f"  过滤掉 {len(original_results) - len(new_results)} 个失败用例，剩余 {len(new_inputs)} 个")
    else:
        print("  未检测到 success 列，默认所有用例成功")
    
    # 过滤后行数检查
    if len(new_inputs) != len(new_results):
        print(f"  错误: 过滤后 YAML 行数 ({len(new_inputs)}) 与 CSV 行数 ({len(new_results)}) 不匹配")
        return False
    
    # 检测 id 列
    has_id_column = 'id' in new_results.columns
    
    # 构建新数据映射：case_id -> (case, result_row)
    new_by_id_with_result = {}
    
    if has_id_column:
        print("  检测到 CSV 包含 id 列，使用严格 id 匹配模式")
        # 检查 YAML 中是否都有 id（若无则自动生成）
        for case in new_inputs:
            ensure_id(case)
        
        # 构建 YAML 的 id 集合
        yaml_by_id = {case['id']: case for case in new_inputs}
        csv_ids = set(new_results['id'])
        yaml_ids = set(yaml_by_id.keys())
        
        if csv_ids != yaml_ids:
            missing_in_csv = yaml_ids - csv_ids
            missing_in_yaml = csv_ids - yaml_ids
            if missing_in_csv:
                print(f"  错误: 以下 id 在 CSV 中缺失: {missing_in_csv}")
            if missing_in_yaml:
                print(f"  错误: 以下 id 在 YAML 中缺失: {missing_in_yaml}")
            return False
        
        # 按 id 关联
        for case_id, case in yaml_by_id.items():
            result_row = new_results[new_results['id'] == case_id].iloc[0].to_dict()
            result_row['soc_version'] = soc_version  # 添加版本信息
            new_by_id_with_result[case_id] = (case, result_row)
    else:
        print("  检测到 CSV 无 id 列，使用顺序对应模式（自动生成 id）")
        for idx, case in enumerate(new_inputs):
            case_id = ensure_id(case)
            result_row = new_results.iloc[idx].to_dict()
            result_row['id'] = case_id
            result_row['soc_version'] = soc_version
            new_by_id_with_result[case_id] = (case, result_row)
    
    # 按 op_name 分组
    op_groups = {}
    for case_id, (case, result_row) in new_by_id_with_result.items():
        op_name = case.get('op_name')
        if not op_name:
            print(f"  警告: 用例 {case_id} 缺少 op_name，跳过")
            continue
        op_groups.setdefault(op_name, []).append((case_id, case, result_row))
    
    total_new = 0
    total_updated = 0
    
    # 对每个 op_name 进行合并
    for op_name, items in op_groups.items():
        if op_name not in db:
            db[op_name] = {'inputs': [], 'results_df': None}
        
        op_db = db[op_name]
        existing_inputs = op_db['inputs']
        existing_results = op_db['results_df']
        
        # 确保 existing_results 有 soc_version 列（若无则添加默认值）
        if existing_results is not None:
            if 'soc_version' not in existing_results.columns:
                existing_results['soc_version'] = 'unknown'
        else:
            # 如果 results 为空，后续会创建
            pass
        
        # 处理每个新用例
        for case_id, case, result_row in items:
            # 检查 inputs 中是否已有该 id 的用例
            input_exists = any(c.get('id') == case_id for c in existing_inputs)
            if not input_exists:
                # 新用例，追加到 inputs
                existing_inputs.append(case)
            
            # 在 results 中查找 (id, soc_version) 匹配的行
            if existing_results is not None and not existing_results.empty:
                match = existing_results[
                    (existing_results['id'] == case_id) & 
                    (existing_results['soc_version'] == soc_version)
                ]
                if not match.empty:
                    # 更新现有行
                    pos = match.index[0]
                    for col, val in result_row.items():
                        existing_results.loc[pos, col] = val
                    total_updated += 1
                else:
                    # 追加新行
                    new_row_df = pd.DataFrame([result_row])
                    existing_results = pd.concat([existing_results, new_row_df], ignore_index=True)
                    total_new += 1
            else:
                # results 为空，直接创建
                new_row_df = pd.DataFrame([result_row])
                existing_results = new_row_df
                total_new += 1
        
        # 更新回 db
        op_db['inputs'] = existing_inputs
        op_db['results_df'] = existing_results
    
    print(f"  新增 {total_new} 个结果行，更新 {total_updated} 个结果行")
    return True

def main():
    # 从 config 获取所有配置
    history_dir = config.HISTORY_DIR
    soc_version = config.SOC_VERSION
    merge_pairs = config.MERGE_PAIRS

    print(f"历史数据库目录: {history_dir}")
    print(f"SOC 版本: {soc_version}")
    print(f"待合并文件对: {len(merge_pairs)} 个\n")

    if not merge_pairs:
        print("错误: MERGE_PAIRS 为空，请先在 config.py 中配置需要合并的文件对。")
        sys.exit(1)

    # 检查所有输入文件是否存在
    for yaml_file, csv_file in merge_pairs:
        yaml_path = Path(yaml_file)
        csv_path = Path(csv_file)
        if not yaml_path.exists():
            print(f"错误: YAML 文件不存在: {yaml_path}")
            sys.exit(1)
        if not csv_path.exists():
            print(f"错误: CSV 文件不存在: {csv_path}")
            sys.exit(1)

    # 加载历史数据库（指定 SOC 版本）
    print(f"加载历史数据库: {history_dir / soc_version}")
    db = load_history_db(history_dir, soc_version)

    # 处理每对新数据
    for yaml_file, csv_file in merge_pairs:
        process_new_data(db, yaml_file, csv_file, soc_version)

    # 保存更新后的数据库
    print("\n保存历史数据库...")
    save_history_db(db, history_dir, soc_version)
    print("完成!")

if __name__ == '__main__':
    main()