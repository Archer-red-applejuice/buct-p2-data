#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
contract_utils.py — 第二期 Harbor Skill 通用契约工具（被各 skill 脚本复用）。

核心职责：
1. load_case()   读 /input/case.json，返回 (case_id, output_contract 顶层字段列表, 整个 case dict)。
2. ensure_fields() 把 output_contract 全部字段补全到 result dict（setdefault 占位），确保"一个字段都不漏"。
3. missing_fields() 返回契约里缺失/为空的字段（供 verify 判 FAIL）。
4. write_result() 写 /app/output/result.json（UTF-8、不转义、键稳定排序）。

独立可跑，不依赖 pandas/matplotlib 等重型库。
"""
import json
import os
import sys

PLACEHOLDER = "未报告"


def load_case(case_path):
    """读 case.json。返回 (case_id, contract_fields, case)。"""
    with open(case_path, "r", encoding="utf-8") as f:
        case = json.load(f)
    case_id = case.get("case_id") or case.get("id") or case.get("challenge_id") or ""
    oc = case.get("output_contract") or case.get("output_contract_fields") or case.get("outputs") or []
    if isinstance(oc, dict):
        fields = sorted(k for k in oc.keys())
    elif isinstance(oc, list):
        fields = [x for x in oc if isinstance(x, str)]
    else:
        fields = []
    return (str(case_id), fields, case)


def ensure_fields(result, fields, placeholder=PLACEHOLDER):
    """把契约字段补全到 result dict（原地修改，返回 result）。缺失或空值用占位。"""
    result = dict(result) if result is not None else {}
    for k in fields:
        v = result.get(k)
        if v is None or v == "" or v == [] or v == {}:
            result[k] = placeholder
    return result


def missing_fields(result, fields):
    """返回契约里缺失（或空）的字段列表。空 = 通过。"""
    result = result or {}
    return [k for k in fields if (k not in result) or result.get(k) in (None, "", [], {})]


def write_result(result, output_dir, indent=2, case_id=None):
    """写 result.json 到 output_dir，返回写入路径。result 里缺 case_id 时用参数补。"""
    os.makedirs(output_dir, exist_ok=True)
    path = os.path.join(output_dir, "result.json")
    if case_id and not result.get("case_id"):
        result["case_id"] = case_id
    payload = {
        "case_id": result.get("case_id", ""),
        "status": result.get("status", "partial"),
        "sources": result.get("sources", []),
        "uncertainty": result.get("uncertainty", []),
    }
    # 契约字段在前，避免覆盖附加信息；键稳定排序
    for k in sorted(result.keys()):
        payload.setdefault(k, result[k])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=indent, sort_keys=True)
    return path


def finalize(result, case, output_dir, indent=2):
    """export 一步到位：按 case 的 output_contract 补全字段 + 填 case_id + 写 result.json。

    case: dict（load_case 返回的第三个值）或 ("case_id", fields) 元组。
    返回写入路径。
    """
    if isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id") or ""
        oc = case.get("output_contract") or case.get("output_contract_fields") or case.get("outputs") or []
        if isinstance(oc, dict):
            fields = sorted(oc.keys())
        else:
            fields = [x for x in oc if isinstance(x, str)]
    else:
        case_id, fields = case
    result = ensure_fields(result, fields)
    if not result.get("case_id"):
        result["case_id"] = str(case_id)
    if not result.get("status"):
        result["status"] = "partial"
    return write_result(result, output_dir, indent=indent, case_id=str(case_id))


def okay(result):
    """标 status=ok。"""
    result["status"] = "ok"
    return result


def partial(result, note):
    """标 status=partial 并记一条 uncertainty/说明。"""
    result["status"] = "partial"
    unc = result.setdefault("uncertainty", [])
    if isinstance(unc, list) and note not in unc:
        unc.append(note)
    return result


def main(argv):
    """selftest 用：python3 contract_utils.py --case X --check 打印契约与缺失。"""
    if "--case" in argv and "--check" in argv:
        case_path = argv[argv.index("--case") + 1]
        case_id, fields, _ = load_case(case_path)
        print("case_id:", case_id)
        print("contract_fields(%d):" % len(fields), fields)
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))