#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
dclean.py — 科研数据清洗 Skill 主脚本（challenge-a0e888fa）。

四子命令：
  scan    --case <case.json> --input <材料目录> --work <工作目录>
  verify  --input <cleaning.json> --work <工作目录>
  export  --input <cleaning.json> --work <工作目录> --output <输出目录>
  selftest --work <临时目录>

职责边界：脚本只做「确定性抽取 + 清洗 + 质量报告 + 导出」，
清洗规则/字段语义/缺失处置策略由 Agent 决定并写入 cleaning.json；
脚本绝不填补缺失、绝不推断总体统计、绝不编造。
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import data_io          # noqa: E402
import contract_utils as cu  # noqa: E402

_DEFAULT_SENTINELS = ["", "NA", "N/A", "na", "n/a", "NaN", "nan", "NULL", "null",
                      "None", "-999", "-9999", "未检测", "未检出", "缺失", "—", "-", "N.D."]

# 常见 mojibake：UTF-8 字节被按 latin-1 误读后的典型串 → 正确字符
_STD_MOJIBAKE = {"Ã©": "é", "Ã¨": "è", "Ãª": "ê", "Ã´": "ô", "Ã§": "ç", "Âµ": "µ",
                 "Â°": "°", "â€™": "’", "Ã ": "à"}


# ---------------------------------------------------------------------------
# 清洗引擎（确定性、可溯源）
# ---------------------------------------------------------------------------
def _repair_mojibake(s, extra_map=None):
    if not isinstance(s, str):
        return s
    orig = s
    for k, v in (extra_map or {}).items():
        s = s.replace(k, v)
    for k, v in _STD_MOJIBAKE.items():
        if k in s:
            s = s.replace(k, v)
    # 通用修复：latin-1 误读的 UTF-8（仅当整串可严格 latin-1 编码且可严格 UTF-8 解码，避免误伤正确文本）
    if re.search(r"[\ufffd]|[\u00c3][\u0080-\u00bf]", s):
        try:
            b = s.encode("latin-1", errors="strict")
            fixed = b.decode("utf-8", errors="strict")
            if fixed != s:
                s = fixed
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return s if s != orig else s


def to_numeric(series, sentinels=None):
    """字符列转数值；哨兵值 → NaN。返回 (num_series, n_sentinel)。"""
    import pandas as pd
    sentinels = set(sentinels or _DEFAULT_SENTINELS)
    s = series.copy()

    def _conv(v):
        if v is None:
            return None
        t = str(v).strip()
        if t in sentinels:
            return None
        t2 = t.replace(",", "").replace("％", "%")
        try:
            return float(t2)
        except ValueError:
            return None

    num = s.apply(_conv)
    n_sentinel = int((s.astype(str).str.strip().isin(sentinels)).sum())
    return pd.to_numeric(num, errors="coerce"), n_sentinel


def _flag_outliers(series, lower, upper):
    return (series < lower) | (series > upper)


def apply_cleaning(df_raw, spec):
    """按 cleaning spec 确定性清洗；返回 (df_clean, log, summary)。

    绝不填补缺失、绝不推断总体统计；缺失仅标注，异常仅标注/按规则剔除并记录。
    """
    import pandas as pd
    df = df_raw.copy()
    log = []
    spec = spec or {}
    field_rules = spec.get("field_rules") or []
    sentinels = spec.get("sentinel_values") or _DEFAULT_SENTINELS
    dedupe_keys = spec.get("dedupe_keys") or []
    out_rules = spec.get("outlier_rules") or []

    # 1) 文本规范化 + 编码修复 + 数值化（逐字段规则）
    for r in field_rules:
        field = r.get("field")
        action = r.get("action", "keep")
        if field not in df.columns:
            log.append({"step": "field", "field": field, "rule": r.get("rule", ""),
                        "action": action, "affected_rows": 0,
                        "reason": r.get("reason", ""), "status": "skipped",
                        "note": "字段不存在"})
            continue
        affected = 0
        if action == "encoding_fix":
            emap = r.get("extra_replacements") or {}
            before = df[field].astype(str)
            df[field] = before.apply(lambda v: _repair_mojibake(v, emap))
            affected = int((before != df[field]).sum())
        elif action == "trim":
            before = df[field].astype(str)
            df[field] = before.str.strip()
            affected = int((before != df[field]).sum())
        elif action == "normalize_case":
            before = df[field].astype(str)
            df[field] = before.str.lower()
            affected = int((before != df[field]).sum())
        elif action == "to_numeric":
            num, n_sent = to_numeric(df[field], sentinels)
            df[field] = num
            affected = n_sent
        elif action == "unit_convert":
            num, _ = to_numeric(df[field], sentinels)
            factor = r.get("factor", 1.0)
            df[field] = (num * factor).round(6)
            affected = int(num.notna().sum())
        elif action == "strip_unit":
            # 提取数值，剥离单位文本（可逆性靠单位列保留）
            df[field] = df[field].astype(str).str.extract(r"(-?[\d\.\,]+)", expand=False)
            affected = int(df[field].notna().sum())
        log.append({"step": "field", "field": field, "rule": r.get("rule", ""),
                    "action": action, "affected_rows": affected,
                    "reason": r.get("reason", ""), "source": r.get("source", ""),
                    "status": "applied"})
    # 2) 去重
    n_before = int(len(df))
    if dedupe_keys:
        keys = [k for k in dedupe_keys if k in df.columns] or list(df.columns)
        dup_mask = df.duplicated(subset=keys, keep="first")
    else:
        dup_mask = df.duplicated(keep="first")
    n_dup = int(dup_mask.sum())
    df = df[~dup_mask].reset_index(drop=True)
    if n_dup:
        log.append({"step": "dedupe", "rule": "按主键去重(保留首条)",
                    "keys": dedupe_keys or ["*"], "affected_rows": n_dup,
                    "reason": spec.get("dedupe_reason", "去除完全/近似重复记录"), "status": "applied"})
    # 3) 异常值处理（仅标注或显式剔除并记录）
    for r in out_rules:
        field = r.get("field")
        if field not in df.columns:
            continue
        num = pd.to_numeric(df[field], errors="coerce")
        lo, hi = r.get("lower"), r.get("upper")
        mask = _flag_outliers(num, lo, hi) if (lo is not None and hi is not None) \
            else pd.Series(False, index=df.index)
        n_out = int(mask.sum())
        action = r.get("action", "flag")
        if action in ("remove", "drop") and n_out:
            df = df[~mask].reset_index(drop=True)
            log.append({"step": "outlier", "field": field, "rule": r.get("rule", ""),
                        "action": "remove", "affected_rows": n_out,
                        "bounds": [lo, hi], "reason": r.get("reason", ""), "status": "applied"})
        else:
            log.append({"step": "outlier", "field": field, "rule": r.get("rule", ""),
                        "action": "flag", "affected_rows": n_out,
                        "bounds": [lo, hi], "reason": r.get("reason", ""), "status": "flagged"})
    summary = {"n_rows_raw": n_before, "n_rows_after": int(len(df)),
               "n_rows_removed": n_before - int(len(df))}
    return df, log, summary


def _qc_report(df_raw, df_clean, log, spec):
    """字段级数据质量报告（数字与结果表一致）。"""
    import pandas as pd
    rows = []
    for c in df_clean.columns:
        s = df_clean[c]
        n = int(len(s))
        sv = spec.get("sentinel_values") or _DEFAULT_SENTINELS
        if pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s):
            txt = s.astype(str).str.strip()
            notna = ~s.isna()
            sent_hits = int(((txt.isin(sv)) & notna).sum())
            missing = int(s.isna().sum()) + sent_hits
        else:
            missing = int(s.isna().sum())
        n_unique = int(s.nunique(dropna=True))
        rows.append({"field": str(c), "n": n, "missing": missing,
                     "missing_rate": round(missing / n, 4) if n else 0.0,
                     "n_unique": n_unique,
                     "dtype": str(s.dtype)})
    dup_raw = int(len(df_raw) - len(df_raw.drop_duplicates()))
    log_summary = {}
    for lg in log:
        key = lg.get("step", "?")
        log_summary[key] = log_summary.get(key, 0) + int(lg.get("affected_rows", 0))
    return {"fields": rows, "n_rows_raw": int(len(df_raw)),
            "n_rows_clean": int(len(df_clean)),
            "n_raw_duplicates": dup_raw,
            "change_summary": log_summary,
            "missing_policy": spec.get("missing_policy", "不填补，仅标注缺失")}


# ---------------------------------------------------------------------------
# 子命令实现
# ---------------------------------------------------------------------------
def _work(args):
    return args.work or os.environ.get("WORK_DIR") or "/app/work"


def _out(args):
    return args.output or os.environ.get("OUT_DIR") or "/app/output"


def cmd_scan(args):
    import data_io
    mat = args.material_dir or args.input_dir
    work = _work(args)
    os.makedirs(work, exist_ok=True)
    case_id, fields, case = cu.load_case(args.case)
    ext = data_io.scan_directory(mat)
    manifest, perr = data_io.persist_raw_tables(mat, work)
    ext["case_id"] = case_id
    ext["contract_fields"] = fields
    ext["output_contract"] = case.get("output_contract") or {}
    ext["manifest"] = manifest
    ext["persist_errors"] = perr
    # 把字典/工单/规则类文档放到最前，便于 Agent 先读口径
    docs = sorted(ext.get("documents") or [],
                  key=lambda d: {"dictionary": 0, "workorder": 1, "rules": 2, "document": 3}
                  .get(d.get("role_hint"), 3))
    ext["documents"] = docs
    data_io.write_json(os.path.join(work, "extracted.json"), ext)
    data_io.write_text(os.path.join(work, "case_id.txt"), case_id)
    data_io.write_json(os.path.join(work, "contract.json"),
                       {"case_id": case_id, "fields": fields,
                        "output_contract": case.get("output_contract") or {}})
    print(json.dumps({"ok": True, "case_id": case_id, "files": len(ext["files"]),
                      "tables": len(ext["tables"]), "documents": len(docs),
                      "contract_fields": fields}, ensure_ascii=False))
    return 0


def _load_analysis(path, work):
    p = path
    if not os.path.isfile(p):
        p2 = os.path.join(work, "cleaning.json")
        if os.path.isfile(p2):
            p = p2
    return data_io.read_json(p)


def cmd_verify(args):
    work = _work(args)
    cont = data_io.read_json(os.path.join(work, "contract.json"), {})
    fields = cont.get("fields", [])
    analysis = _load_analysis(args.input, work) or {}
    acontract = analysis.get("contract") or {}
    rich_fields = {"cleaned_table", "cleaning_rules", "data_quality_report", "change_log"}
    missing = [f for f in fields
               if acontract.get(f) in (None, "", [], {}) and f not in rich_fields]
    checks = [{"field": f,
               "covered": acontract.get(f) not in (None, "", [], {}) or f in rich_fields,
               "note": ""} for f in fields]
    # 结构自检：清洗 spec 是否存在
    warnings = []
    if not analysis.get("cleaning"):
        warnings.append("analysis.json 缺 cleaning 段；建议至少给出 field_rules/dedupe_keys")
    r = {"ok": len(missing) == 0, "fail_count": len(missing),
         "missing": missing, "contract_check": checks, "warnings": warnings}
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r["ok"] else 1


def cmd_export(args):
    import pandas as pd
    work = _work(args)
    out = _out(args)
    os.makedirs(out, exist_ok=True)
    cont = data_io.read_json(os.path.join(work, "contract.json"), {})
    fields = cont.get("fields", [])
    case_id = (data_io.read_text_file(os.path.join(work, "case_id.txt")) or {}).get("text", "").strip()
    manifest = data_io.read_json(os.path.join(work, "extracted.json"), {}).get("manifest", [])
    analysis = _load_analysis(args.input, work) or {}
    spec = analysis.get("cleaning") or {}

    cleaned_paths, log_all, qc_all = [], [], []
    for entry in manifest:
        try:
            df_raw = data_io.load_manifest_table(entry)
        except Exception as e:
            log_all.append({"step": "load", "note": "表 %s 读取失败: %s" % (entry.get("name"), e)})
            continue
        df_clean, log, summary = apply_cleaning(df_raw, spec)
        base = "cleaned_%03d.csv" % entry.get("index", 0)
        df_clean.to_csv(os.path.join(out, base), index=False, encoding="utf-8")
        cleaned_paths.append({"name": entry.get("name"), "file": base,
                              "source": entry.get("csv"), "n_rows": summary["n_rows_after"]})
        for lg in log:
            lg["table"] = entry.get("name")
            lg["origin_locator"] = "%s!#L1" % entry.get("name")
        log_all += log
        qc_all.append({"table": entry.get("name"), "quality": _qc_report(df_raw, df_clean,
                        [l for l in log if l.get("table") == entry.get("name")], spec)})

    # 写 cleaning_log.jsonl
    log_path = os.path.join(out, "cleaning_log.jsonl")
    with open(log_path, "w", encoding="utf-8") as f:
        for lg in log_all:
            f.write(json.dumps(lg, ensure_ascii=False) + "\n")
    # 写 data_quality_report.md
    qmd = _render_qc_md(qc_all, analysis.get("summary", ""))
    data_io.write_text(os.path.join(out, "data_quality_report.md"), qmd)
    # 写 cleaning_rules.md
    data_io.write_text(os.path.join(out, "cleaning_rules.md"),
                       _render_rules_md(spec, log_all))

    # ---- 组装 result.json ----
    gaps = list(analysis.get("gaps") or [])
    contract = dict(analysis.get("contract") or {})
    # 富内容结果（尽力覆盖契约字段）
    rich = {
        "cleaned_table": cleaned_paths[0] if cleaned_paths else "未报告",
        "cleaned_tables": cleaned_paths,
        "cleaning_rules": spec.get("field_rules") or [],
        "data_quality_report": qmd,
        "change_log": log_all,
        "cleaning_log": log_all,
        "data_dictionary": spec.get("data_dictionary") or {},
    }
    result = {
        "status": "ok" if cleaned_paths else "partial",
        "summary": analysis.get("summary", ""),
        "sources": analysis.get("sources") or _default_sources(manifest),
        "uncertainty": list(analysis.get("uncertainty") or []),
        "gaps": gaps,
        "artifacts": [c["file"] for c in cleaned_paths] + ["cleaning_log.jsonl",
                     "data_quality_report.md", "cleaning_rules.md"],
    }
    for f in fields:
        val = contract.get(f)
        if val in (None, "", [], {}):
            val = rich.get(f)
        if val in (None, "", [], {}):
            val = "未报告（材料未提供 %s）" % f
            gaps.append({"field": f, "reason": "清洗材料/规则未覆盖"})
        result[f] = val
    # 冗余兜底：把 rich 未覆盖的字段也并入
    for k, v in rich.items():
        result.setdefault(k, v)
    result["verification"] = {
        "contract_fields_checked": len(fields),
        "contract_fields_missing": len(cu.missing_fields(result, fields)),
    }
    result["contract_check"] = [{"field": f, "covered": cu.missing_fields(result, [f]) == [],
                                 "note": "" if cu.missing_fields(result, [f]) == [] else "占位"} for f in fields]
    cu.finalize(result, (case_id, fields), out)
    print(json.dumps({"ok": True, "result": os.path.join(out, "result.json"),
                      "artifacts": result["artifacts"]}, ensure_ascii=False))
    return 0


def _default_sources(manifest):
    return [{"type": "table", "name": m.get("name"), "source": m.get("source")} for m in manifest]


def _render_qc_md(qc_all, summary):
    lines = ["# 数据质量报告", "", "> 本报告数字由清洗脚本确定算出，与清洗后表一一对应。"]
    if summary:
        lines += ["", "## 概述", "", summary]
    for q in qc_all:
        lines += ["", "## 表 %s" % q["table"]]
        qc = q["quality"]
        lines += ["", "原始行数 %d → 清洗后 %d；原始整行重复 %d。" %
                  (qc["n_rows_raw"], qc["n_rows_clean"], qc["n_raw_duplicates"]),
                  "", "| 字段 | n | 缺失 | 缺失率 | 唯一值 | dtype |",
                  "|-|-|-|-|-|-|"]
        for row in qc["fields"]:
            lines.append("| %s | %d | %d | %.2f%% | %d | %s |" %
                         (row["field"], row["n"], row["missing"],
                          row["missing_rate"] * 100, row["n_unique"], row["dtype"]))
        lines += ["", "改动汇总：", "```", json.dumps(qc["change_summary"], ensure_ascii=False), "```"]
    lines += ["", "## 缺失处置声明", "", "本清洗**不填补缺失、不推断总体统计**；缺失值仅标注为缺失，"
              "哨兵值按规则映射为缺失而不改写原始语义。"]
    return "\n".join(lines)


def _render_rules_md(spec, log_all):
    lines = ["# 清洗规则（可溯源）", "", "每条改动可追踪到字段 + 规则 + 影响行数。", "",
             "```json", json.dumps(spec, ensure_ascii=False, indent=2), "```", "",
             "## 执行日志", "", "| 步骤 | 表 | 字段 | 规则 | 影响行数 | 理由 |",
             "|-|-|-|-|-|-|"]
    for lg in log_all:
        lines.append("| %s | %s | %s | %s | %d | %s |" %
                     (lg.get("step", ""), lg.get("table", ""), lg.get("field", ""),
                      lg.get("rule", ""), int(lg.get("affected_rows", 0)), lg.get("reason", "")))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# selftest
# ---------------------------------------------------------------------------
def _demo_analyze(extracted):
    """离线自检用：从 extracted.json 自动生成示例清洗 spec（非模型，不冒充正式结果）。

    kind 驱动：text→编码修复+trim，categorical→trim，numeric(含哨兵)→数值化；
    异常值按 profile 的 IQR 上下界标注（不自动剔除）。
    """
    field_rules, outlier_rules = [], []
    for t in extracted.get("tables", [])[:1]:
        src = t.get("file", "")
        for c in t.get("columns", []):
            name, kind = c["name"], c.get("kind", "text")
            if kind == "text":
                field_rules.append({"field": name, "action": "encoding_fix",
                                    "rule": "修复 UTF-8/latin-1 误读序列",
                                    "reason": "编码故障修复", "source": src})
                field_rules.append({"field": name, "action": "trim",
                                    "rule": "去除首尾空白", "reason": "规范化文本", "source": src})
            elif kind == "categorical":
                field_rules.append({"field": name, "action": "trim",
                                    "rule": "去除首尾空白", "reason": "规范化", "source": src})
            elif kind in ("numeric", "numeric_str"):
                field_rules.append({"field": name, "action": "to_numeric",
                                    "rule": "转为数值；哨兵值(未检测/N.D./空)→缺失标注",
                                    "reason": "数值化", "source": src})
        for o in t.get("outliers_iqr", []):
            if o.get("lower") is not None and o.get("upper") is not None:
                outlier_rules.append({"field": o.get("column"),
                                      "rule": "超出 1.5×IQR 范围标注异常(不自动剔除)",
                                      "lower": o["lower"], "upper": o["upper"], "action": "flag",
                                      "reason": "超出 1.5×IQR 范围", "source": src})
    return {
        "case_id": extracted.get("case_id"),
        "task_type": "clean",
        "summary": "离线自检生成的示例清洗方案（仅验证链，不冒充正式结果）。",
        "cleaning": {
            "field_rules": field_rules,
            "sentinel_values": _DEFAULT_SENTINELS,
            "dedupe_keys": [],
            "dedupe_reason": "去除完全重复记录",
            "outlier_rules": outlier_rules,
            "missing_policy": "不填补，仅标注缺失",
        },
        "contract": {},
    }


def cmd_selftest(args):
    skill = data_io.resolve_skill_dir(args.skill_dir)
    demo_case = os.path.join(skill, "demo", "case.json")
    demo_mat = os.path.join(skill, "demo", "materials")
    work = args.work or os.path.join(skill, "demo", "work")
    out = args.output or os.path.join(skill, "demo", "output")
    import shutil
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    checks = []
    try:
        # 1 scan
        ns = argparse.Namespace(case=demo_case, input_dir=demo_mat, work=work,
                                material_dir=demo_mat, skill_dir=skill)
        rc = cmd_scan(ns)
        checks.append(("scan", rc == 0))
        ext = data_io.read_json(os.path.join(work, "extracted.json"), {})
        fields = ext.get("contract_fields", [])
        # 2 生成示例分析
        analysis = _demo_analyze(ext)
        ajson = os.path.join(work, "cleaning.json")
        data_io.write_json(ajson, analysis)
        # 3 verify
        nv = argparse.Namespace(input=ajson, work=work, skill_dir=skill)
        rc = cmd_verify(nv)
        checks.append(("verify", rc == 0))
        # 4 export
        ne = argparse.Namespace(input=ajson, work=work, output=out, skill_dir=skill)
        rc = cmd_export(ne)
        checks.append(("export", rc == 0))
        result = data_io.read_json(os.path.join(out, "result.json"), {})
        miss = cu.missing_fields(result, fields)
        checks.append(("contract_coverage", len(miss) == 0))
        checks.append(("status_valid", result.get("status") in ("ok", "partial")))
    except Exception as e:
        checks.append(("exception", False))
        print("EXCEPTION:", repr(e))
    for name, ok in checks:
        print(("PASS" if ok else "FAIL"), "-", name)
    return 0 if all(ok for _, ok in checks) else 1


# ---------------------------------------------------------------------------
def build_parser():
    p = argparse.ArgumentParser(description="dclean — 科研数据清洗 Skill")
    p.add_argument("--skill-dir", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("scan")
    s1.add_argument("--case", required=True)
    s1.add_argument("--input", dest="input_dir", required=True)
    s1.add_argument("--work", default=None)
    s1.add_argument("material_dir", nargs="?")
    s1.set_defaults(func=cmd_scan)
    s2 = sub.add_parser("verify")
    s2.add_argument("--input", dest="input", required=True)
    s2.add_argument("--work", default=None)
    s2.add_argument("path", nargs="?")
    s2.set_defaults(func=cmd_verify)
    s3 = sub.add_parser("export")
    s3.add_argument("--input", dest="input", required=True)
    s3.add_argument("--work", default=None)
    s3.add_argument("--output", default=None)
    s3.add_argument("path", nargs="?")
    s3.set_defaults(func=cmd_export)
    s4 = sub.add_parser("selftest")
    s4.add_argument("--work", default=None)
    s4.add_argument("--output", default=None)
    s4.set_defaults(func=cmd_selftest)
    return p


def main(argv):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))