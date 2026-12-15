#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
data_io.py — 科研数据分析 Skill 共享「数据读取 + 剖面探查」工具。

职责（被各包 scripts/<main>.py 复用）：
1. 稳定读入 csv / tsv / sqlite / xlsx / json / md / yaml / txt 实际数据，
   自动探查编码、分隔符、表头，不因文件名/标签暗示补造内容。
2. 剖面探查：schema / 缺失 / 重复 / 异常值(IQR) / 编码故障，产出带 source/file/line 定位。
3. sqlite 只读访问（file:...?mode=ro&immutable=1），绝不写库。
4. 通用小工具：路径解析、JSON/文本读写。

本模块独立可跑；探查阶段只依赖 pandas（缺失时优雅降级为纯文本读取）。
"""
import csv
import io
import json
import os
import re
import sqlite3
import sys

try:
    import pandas as pd
    import numpy as np
    _HAS_PANDAS = True
except Exception:
    pd = None
    np = None
    _HAS_PANDAS = False

# 尝试读取的顺序；gb18030 覆盖 gbk，latin-1/cp1252 兜底（永不抛错）
_ENCODINGS = ["utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1", "cp1252"]
# 编码故障信号：替换符 U+FFFD + 常见 mojibake 序列
_MOJIBAKE_RE = re.compile(r"[\ufffd\u00c3][\x80-\xbf]|\u00e2[\u20ac\u201e\u20ac]|\u00c2[\xa0-\xbf]|[\ufffd]")
_NUMERIC_RE = re.compile(r"^-?[\d,\.]+\s*[eE]?[+-]?\d*$")

_TABLE_EXTS = {".csv", ".tsv", ".txt", ".dat", ".tab"}
_SQLITE_EXTS = {".db", ".sqlite", ".sqlite3", ".db3"}
_XLSX_EXTS = {".xlsx", ".xls", ".xlsm"}
_TEXT_EXTS = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tsv", ".log"}


# ---------------------------------------------------------------------------
# 基础读写
# ---------------------------------------------------------------------------
def decode_bytes(raw):
    """返回 (text, encoding)；失败降级 utf-8(replace)。"""
    if isinstance(raw, str):
        return raw, "str"
    for enc in _ENCODINGS:
        try:
            return raw.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8(replace)"


def read_text_file(path):
    """读文本文件，返回 {path,encoding,size,text,lines}。"""
    try:
        raw = open(path, "rb").read()
    except OSError as e:
        return {"path": path, "error": str(e), "text": "", "lines": 0, "size": 0, "encoding": None}
    text, enc = decode_bytes(raw)
    return {"path": path, "encoding": enc, "size": len(raw),
            "text": text, "lines": text.count("\n") + 1}


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
    return path


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


# ---------------------------------------------------------------------------
# 路径解析（对齐 README §3：--skill-dir / SKILL_DIR / 脚本上级）
# ---------------------------------------------------------------------------
def resolve_skill_dir(explicit=None):
    if explicit:
        return os.path.abspath(explicit)
    env = os.environ.get("SKILL_DIR")
    if env:
        return os.path.abspath(env)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resolve_work_dir(explicit=None):
    if explicit:
        return os.path.abspath(explicit)
    env = os.environ.get("WORK_DIR")
    if env:
        return os.path.abspath(env)
    return "/app/work"


def resolve_output_dir(explicit=None):
    if explicit:
        return os.path.abspath(explicit)
    env = os.environ.get("OUT_DIR")
    if env:
        return os.path.abspath(env)
    return "/app/output"


# ---------------------------------------------------------------------------
# 表格读取
# ---------------------------------------------------------------------------
def _sniff_delimiter(text):
    """嗅探分隔符；返回 (delimiter, has_header)。"""
    try:
        sample = "\n".join(text.splitlines()[:50])
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delim = dialect.delimiter
    except Exception:
        # 按出现频率粗估
        for d in [",", "\t", ";", "|"]:
            if d in text:
                delim = d
                break
        else:
            delim = ","
    try:
        has_header = csv.Sniffer().has_header(text[:8192])
    except Exception:
        has_header = True
    return delim, has_header


def read_csv_table(path):
    """读 CSV/TSV 为 (df, meta) 列表（多表按文件单表）。稳健，不抛错。"""
    info = read_text_file(path)
    if info.get("error"):
        return [], [{"file": path, "error": info["error"]}]
    delim, has_header = _sniff_delimiter(info["text"])
    if pd is None:
        return [], [{"file": path, "error": "pandas 不可用"}]
    df = None
    for header_arg in ([0] if has_header else [None]):
        try:
            df = pd.read_csv(io.StringIO(info["text"]), sep=delim, header=header_arg,
                             engine="python", on_bad_lines="skip", skip_blank_lines=True)
            break
        except Exception:
            continue
    if df is None:
        try:
            df = pd.read_csv(io.StringIO(info["text"]), sep=delim, header=0, dtype=str)
        except Exception as e:
            return [], [{"file": path, "error": "csv 解析失败: %s" % e}]
    meta = {"file": path, "kind": "csv", "delimiter": delim,
            "has_header": bool(has_header), "encoding": info["encoding"]}
    return [(df, meta)], []


def read_xlsx_tables(path):
    """读 xlsx 各 sheet 为 (df, meta) 列表。"""
    if pd is None:
        return [], [{"file": path, "error": "pandas 不可用"}]
    out, errs = [], []
    try:
        sheets = pd.read_excel(path, sheet_name=None)
    except Exception as e:
        return [], [{"file": path, "error": "xlsx 解析失败: %s" % e}]
    for name, df in sheets.items():
        if df is None or df.empty and len(df.columns) == 0:
            continue
        out.append((df, {"file": path, "kind": "xlsx", "sheet": name}))
    return out, errs


def read_sqlite_tables(path):
    """只读打开 sqlite，返回 (df, meta) 列表 + 错误列表。绝不写库。"""
    if pd is None:
        return [], [{"file": path, "error": "pandas 不可用"}]
    out, errs = [], []
    uri = "file:%s?mode=ro&immutable=1" % path.replace("\\", "/")
    con = None
    try:
        con = sqlite3.connect(uri, uri=True)
        cur = con.cursor()
        cur.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') ORDER BY name")
        objs = cur.fetchall()
        for name, typ in objs:
            try:
                df = pd.read_sql_query("SELECT * FROM %s" % _quote_ident(name), con)
                out.append((df, {"file": path, "kind": "sqlite", "object": name, "object_type": typ}))
            except Exception as e:
                errs.append({"file": path, "object": name, "error": "表 %s 读取失败: %s" % (name, e)})
    except Exception as e:
        errs.append({"file": path, "error": "sqlite 打开失败: %s" % e})
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
    return out, errs


def _quote_ident(name):
    return '"%s"' % name.replace('"', '""')


def read_table_file(path):
    """按扩展名分派，返回 (dfs, errs)。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in _SQLITE_EXTS:
        return read_sqlite_tables(path)
    if ext in _XLSX_EXTS:
        return read_xlsx_tables(path)
    return read_csv_table(path)


# ---------------------------------------------------------------------------
# 剖面探查
# ---------------------------------------------------------------------------
def _col_kind(series):
    if pd is None:
        return "unknown"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    # 对象列：尝试看是否都是数值字符串
    drop = series.dropna()
    if len(drop) == 0:
        return "text"
    numeric = drop.astype(str).str.strip().str.replace(",", "", regex=False).str.match(_NUMERIC_RE)
    if numeric.mean() > 0.9:
        return "numeric_str"
    if drop.nunique() <= max(2, int(len(drop) ** 0.5) + 1) and len(drop) >= 5:
        return "categorical"
    return "text"


def _series_profile(series):
    s = series
    n = int(len(s))
    missing = int(s.isna().sum())
    n_unique = int(s.nunique(dropna=True))
    profile = {"name": str(s.name), "n": n, "missing": missing,
               "missing_rate": round(missing / n, 4) if n else 0.0,
               "n_unique": n_unique, "kind": _col_kind(s)}
    if profile["kind"] in ("numeric", "numeric_str"):
        try:
            num = pd.to_numeric(s, errors="coerce")
            profile["min"] = _f(num.min())
            profile["max"] = _f(num.max())
            profile["mean"] = _f(num.mean())
            profile["median"] = _f(num.median())
            profile["std"] = _f(num.std())
        except Exception:
            pass
    return profile


def _f(x):
    """浮点安全格式化：NaN→None，否则保留 6 位有效。"""
    if x is None:
        return None
    try:
        if pd.isna(x):
            return None
        return float(round(float(x), 6))
    except Exception:
        return None


def detect_duplicates(df):
    """整行重复 + 近似重复（键列去重后仍重复）。"""
    n_rows = int(len(df))
    if n_rows == 0:
        return {"n_rows": 0, "n_duplicate_rows": 0, "duplicate_groups": []}
    dup_mask = df.duplicated(keep=False)
    n_dup = int(dup_mask.sum())
    groups = []
    if n_dup:
        try:
            dup_df = df[dup_mask]
            g = dup_df.groupby(list(df.columns), dropna=False).size()
            for key, cnt in g.items():
                if cnt > 1:
                    groups.append({"key": _key_to_str(key), "count": int(cnt)})
        except Exception:
            pass
    return {"n_rows": n_rows, "n_duplicate_rows": n_dup,
            "n_duplicate_groups": len(groups), "duplicate_groups": groups[:20]}


def _key_to_str(key):
    if isinstance(key, tuple):
        return [str(x) for x in key]
    return str(key)


def detect_outliers_iqr(df):
    """数值列 IQR 异常值检测。"""
    out = []
    if pd is None:
        return out
    for c in df.columns:
        s = pd.to_numeric(df[c], errors="coerce")
        if s.notna().sum() < 4:
            continue
        q1, q3 = s.quantile(0.25), s.quantile(0.75)
        iqr = q3 - q1
        if iqr == 0 or pd.isna(iqr):
            continue
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        mask = (s < lo) | (s > hi)
        n = int(mask.sum())
        if n:
            out.append({"column": str(c), "method": "IQR(1.5)",
                        "lower": _f(lo), "upper": _f(hi),
                        "count": n, "row_indices": _row_indices(mask)})
    return out


def _row_indices(mask):
    try:
        idx = [int(i) for i in np.where(mask.values)[0]]
    except Exception:
        idx = [int(i) for i, m in enumerate(mask.tolist()) if m]
    return idx[:50]


def detect_encoding_faults(df):
    """对象列编码故障（mojibake / 替换符）检测。"""
    out = []
    for c in df.columns:
        s = df[c]
        if not (pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)):
            continue
        bad_rows = []
        for i, v in enumerate(s):
            if isinstance(v, str) and _MOJIBAKE_RE.search(v):
                bad_rows.append(int(i))
        if bad_rows:
            out.append({"column": str(c), "count": len(bad_rows),
                        "row_indices": bad_rows[:50]})
    return out


def _line_for_index(i, header_offset):
    """把 0-based 数据行号换算成 1-based 文件行号（header 占 header_offset 行）。"""
    return int(i) + header_offset + 1


def profile_table(df, name, source, locator_base=None, header_offset=1):
    """单表剖面（带 source/file/line 定位）。"""
    n_rows, n_cols = int(len(df)), int(len(df.columns))
    columns = [_series_profile(df[c]) for c in df.columns]
    profile = {
        "name": name,
        "source": source,
        "file": (source or {}).get("file") if isinstance(source, dict) else source,
        "n_rows": n_rows,
        "n_cols": n_cols,
        "columns": columns,
        "duplicates": detect_duplicates(df),
        "outliers_iqr": detect_outliers_iqr(df),
        "encoding_faults": detect_encoding_faults(df),
        "missing_total": int(df.isna().sum().sum()),
        "sample_rows": _sample_rows(df, 5),
    }
    # 补行级定位
    profile["duplicates"]["file"] = profile["file"]
    for o in profile["outliers_iqr"]:
        o["line"] = [_line_for_index(i, header_offset) for i in o["row_indices"][:10]]
    for e in profile["encoding_faults"]:
        e["line"] = [_line_for_index(i, header_offset) for i in e["row_indices"][:10]]
    return profile


def _sample_rows(df, n=5):
    if len(df) == 0:
        return []
    head = df.head(n)
    return head.astype(object).where(pd.notna(head), None).values.tolist()


# ---------------------------------------------------------------------------
# 目录扫描 → extracted 结构
# ---------------------------------------------------------------------------
def scan_directory(root):
    """扫描材料目录，返回 extracted 结构 dict（供 scan 子命令写入）。"""
    files, documents, tables, errs = [], [], [], []
    if not os.path.isdir(root):
        return {"root": root, "error": "目录不存在", "files": [], "documents": [],
                "tables": [], "errors": []}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fn in sorted(filenames):
            if fn.startswith("."):
                continue
            p = os.path.join(dirpath, fn)
            ext = os.path.splitext(fn)[1].lower()
            rel = os.path.relpath(p, root)
            try:
                size = os.path.getsize(p)
            except OSError:
                size = 0
            entry = {"path": p, "rel": rel, "name": fn, "ext": ext, "size": size}
            if ext in _SQLITE_EXTS:
                entry["type"] = "table/sqlite"
                dfs, e = read_sqlite_tables(p)
                for i, (df, meta) in enumerate(dfs):
                    name = "%s:%s" % (rel, meta.get("object", i))
                    tables.append(profile_table(df, name, meta))
                errs += e
            elif ext in _XLSX_EXTS:
                entry["type"] = "table/xlsx"
                dfs, e = read_xlsx_tables(p)
                for i, (df, meta) in enumerate(dfs):
                    name = "%s[%s]" % (rel, meta.get("sheet", i))
                    tables.append(profile_table(df, name, meta))
                errs += e
            elif ext in _TABLE_EXTS:
                # csv/tsv 也可能是"数据字典/工单"类文本，先读文本再决定
                text_info = read_text_file(p)
                dfs, e = read_csv_table(p)
                if dfs:
                    entry["type"] = "table/csv"
                    for i, (df, meta) in enumerate(dfs):
                        tables.append(profile_table(df, rel, meta))
                else:
                    entry["type"] = "text"
                    documents.append(_doc_entry(p, rel, text_info))
                errs += e
            elif ext in _TEXT_EXTS or ext in {".yaml", ".yml", ".toml"}:
                entry["type"] = "text"
                documents.append(_doc_entry(p, rel, read_text_file(p)))
            else:
                entry["type"] = "unknown"
            files.append(entry)
    return {"root": root, "files": files, "documents": documents,
            "tables": tables, "errors": errs}


def _doc_entry(p, rel, info):
    text = info.get("text", "")
    lines = text.splitlines()
    # 粗略判定角色：含"字典/dictionary/单位/unit/QC/规则/rule/工单/workorder"等关键词
    role_hint = "document"
    low = text[:2000].lower()
    if any(k in low for k in ["字典", "dictionary", "data dictionary", "字段", "field"]):
        role_hint = "dictionary"
    elif any(k in low for k in ["工单", "workorder", "work order", "清洗", "cleaning", "任务", "task"]):
        role_hint = "workorder"
    elif any(k in low for k in ["规则", "rule", "qc", "质量", "单位", "unit", "范围", "range"]):
        role_hint = "rules"
    return {"path": p, "rel": rel, "encoding": info.get("encoding"),
            "lines": info.get("lines"), "size": info.get("size"),
            "role_hint": role_hint,
            "preview": "\n".join(lines[:40]),
            "head_offsets": [i + 1 for i in range(min(5, len(lines)))]}


def _sanitize(name):
    """把任意字符串转成安全文件名片段。"""
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_\-]+", "_", str(name))
    return s.strip("_") or "table"


def _table_display_name(rel, meta):
    kind = (meta or {}).get("kind", "")
    obj = (meta or {}).get("object") or (meta or {}).get("sheet")
    if obj:
        return "%s:%s" % (rel, obj)
    return rel


def read_raw_strings(path):
    """把表格读成全字符串 DataFrame（保留原始文本，含空串，不 coerce NaN）。"""
    if pd is None:
        return [], [{"file": path, "error": "pandas 不可用"}]
    ext = os.path.splitext(path)[1].lower()
    if ext in _SQLITE_EXTS:
        dfs, errs = read_sqlite_tables(path)
        return [(df.astype(str), m) for df, m in dfs], errs
    if ext in _XLSX_EXTS:
        dfs, errs = read_xlsx_tables(path)
        return [(df.astype(str), m) for df, m in dfs], errs
    info = read_text_file(path)
    if info.get("error"):
        return [], [{"file": path, "error": info["error"]}]
    delim, has_header = _sniff_delimiter(info["text"])
    if not has_header:
        return [], [{"file": path, "error": "无表头，跳过原始快照"}]
    try:
        df = pd.read_csv(io.StringIO(info["text"]), sep=delim, header=0,
                         dtype=str, keep_default_na=False)
        return [(df, {"file": path, "kind": "csv", "delimiter": delim})], []
    except Exception as e:
        return [], [{"file": path, "error": "原始读取失败: %s" % e}]


def persist_raw_tables(root, work_dir):
    """把材料目录每张表按原始字符串落盘 work/tables/<idx>__<name>.csv，返回 manifest。"""
    manifest, errors = [], []
    idx = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fn in sorted(filenames):
            if fn.startswith("."):
                continue
            p = os.path.join(dirpath, fn)
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (_TABLE_EXTS | _SQLITE_EXTS | _XLSX_EXTS):
                continue
            rel = os.path.relpath(p, root)
            dfs, errs = read_raw_strings(p)
            for df, meta in dfs:
                name = _table_display_name(rel, meta)
                base = "%03d__%s" % (idx, _sanitize(name)[:60])
                csv_path = os.path.join(work_dir, "tables", base + ".csv")
                os.makedirs(os.path.dirname(csv_path), exist_ok=True)
                df.to_csv(csv_path, index=False, encoding="utf-8")
                manifest.append({
                    "index": idx, "name": name, "csv": csv_path, "rel": rel,
                    "kind": (meta or {}).get("kind"), "object": (meta or {}).get("object"),
                    "n_rows": int(len(df)), "n_cols": int(len(df.columns)),
                    "columns": [str(c) for c in df.columns],
                })
                idx += 1
            errors += errs
    return manifest, errors


def load_manifest_table(entry):
    """从 manifest 条目读回 DataFrame（原始字符串），供 export 计算。"""
    df = pd.read_csv(entry["csv"], dtype=str, keep_default_na=False)
    return df


if __name__ == "__main__":
    if len(sys.argv) > 1:
        root = sys.argv[1]
        print(json.dumps(scan_directory(root), ensure_ascii=False, indent=2))
    else:
        print(__doc__)
