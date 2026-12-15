#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""viz.py — skill-dviz-9562cc8d 数据可视化主脚本（第二期 Harbor 竞赛 data 赛道）

职责：
- scan   扫描材料目录，探查 schema/缺失/重复/异常/编码故障，落盘 extracted.json 与工作副本
- verify 校验 analysis.json 是否覆盖 case.json 输出契约字段
- export 按 analysis.json 的 charts 方案生成与数据结构匹配的图表（bar/histogram/scatter/box/line/heatmap），
        导出 SVG + PNG，写覆盖契约字段的 result.json 到输出目录
- selftest 用 demo 材料端到端跑 scan→verify→export

脚本只做确定性绘图；图表方案（每张图的类型/轴/着色）由 Agent 决定并写入 analysis.json。
图注与编码口径见 reference/result_schema.md。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import data_io            # noqa: E402
import contract_utils as cu  # noqa: E402

try:
    import numpy as np
    import pandas as pd
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except Exception:  # pragma: no cover
    np = pd = plt = None

_CHART_TYPES = ("bar", "histogram", "scatter", "box", "line", "heatmap")
_PALETTE = {"bar": "#4C72B0", "hist": "#55A868", "box": "#8172B2",
            "scatter": "#C44E52", "line": "#64B5CD"}


def _setup_mpl():
    if plt is None:
        return
    plt.rcParams["figure.dpi"] = 120
    plt.rcParams["axes.unicode_minus"] = False
    # DejaVu Sans 保证 ASCII 标签一定可渲染；CJK 图内文字尽量少用，避免无中文字体的 tofu。
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Noto Sans CJK SC",
                                       "SimHei", "Arial Unicode MS", "WenQuanYi Zen Hei"]


def _work(args):
    return args.work or os.environ.get("WORK_DIR") or "/app/work"


def _out(args):
    return args.output or os.environ.get("OUT_DIR") or "/app/output"


def _load_analysis(path, work, name="analysis.json"):
    if os.path.isfile(path):
        return data_io.read_json(path, {})
    p = os.path.join(work, name)
    return data_io.read_json(p, {}) if os.path.isfile(p) else {}


def _slug(text):
    out = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in (text or "fig"))
    return out[:40] or "fig"


# ---------------------------------------------------------------------------
# 数据结构判定 + 图表构建
# ---------------------------------------------------------------------------
def _num(df, col):
    return pd.to_numeric(df[col], errors="coerce")


def _col_role(df, col):
    """返回列的数据结构角色：continuous / categorical / missing / empty。"""
    if col is None or col not in df.columns:
        return "missing"
    s = df[col]
    n = len(s)
    if n == 0:
        return "empty"
    num = _num(df, col)
    if num.notna().sum() >= 0.8 * n:
        return "continuous"
    return "categorical"


def _finalize_fig(fig, spec, xlabel, ylabel, source, color_label=None):
    ax = fig.axes[0]
    ax.set_title(spec.get("title") or "", fontsize=11)
    ax.set_xlabel(xlabel or "")
    ax.set_ylabel(ylabel or "")
    if color_label and any(l.get_text() for l in ax.legend_ if l.get_text()):
        pass
    if color_label:
        try:
            ax.legend(title=color_label, fontsize=8)
        except Exception:
            pass
    fig.text(0.995, 0.005, "source: %s" % (source or ""),
             ha="right", va="bottom", fontsize=7, color="#888888")
    try:
        fig.tight_layout()
    except Exception:
        pass
    return fig


def _chart_bar(df, spec, source):
    x, y = spec.get("x"), spec.get("y")
    if x not in df.columns:
        raise ValueError("x 列 %s 不存在" % x)
    xv = df[x].astype(str).replace({"": "(blank)", "nan": "(missing)"}).fillna("(missing)")
    fig, ax = plt.subplots(figsize=(6, 4))
    if y and y in df.columns:
        sub = pd.DataFrame({"_x": xv, "_y": _num(df, y)}).dropna()
        grp = sub.groupby("_x")["_y"].mean().sort_values()
        grp.plot(kind="bar", ax=ax, color=_PALETTE["bar"])
        rationale = "bar：分类 x 上连续 y 的均值比较（x=分类/categorical，y=连续/continuous）"
        ylabel = "mean(%s)" % y
    else:
        vc = xv.value_counts()
        vc.plot(kind="bar", ax=ax, color=_PALETTE["bar"])
        ratio_desc = ""
        rationale = "bar：分类 x 的频数分布（x=分类/categorical，无 y）"
        ylabel = "count"
    ax.tick_params(axis="x", rotation=45)
    return _finalize_fig(fig, spec, x, ylabel, source), rationale


def _chart_hist(df, spec, source):
    x = spec.get("x")
    if x not in df.columns:
        raise ValueError("x 列 %s 不存在" % x)
    s = _num(df, x).dropna()
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.hist(s, bins=spec.get("bins") or "auto", color=_PALETTE["hist"], edgecolor="white")
    ax.axvline(float(s.mean()), color="#C44E52", linestyle="--", label="mean=%.3g" % s.mean())
    ax.axvline(float(s.median()), color="#E69F00", linestyle=":", label="median=%.3g" % s.median())
    ax.legend(fontsize=8)
    rationale = "histogram：单连续变量的分布形态（x=连续/continuous）"
    return _finalize_fig(fig, spec, x, "frequency", source), rationale


def _chart_scatter(df, spec, source):
    x, y = spec.get("x"), spec.get("y")
    color = spec.get("color")
    if x not in df.columns or y not in df.columns:
        raise ValueError("x/y 列不存在")
    sub = pd.DataFrame({"_x": _num(df, x), "_y": _num(df, y)})
    color_role = "none"
    if color and color in df.columns:
        sub["_c"] = df[color].astype(str)
        color_role = "categorical"
    sub = sub.dropna()
    fig, ax = plt.subplots(figsize=(6, 4))
    if "_c" in sub.columns:
        cats = sorted(sub["_c"].unique())
        cmap = plt.get_cmap("tab10", max(len(cats), 1))
        for i, c in enumerate(cats):
            m = sub["_c"] == c
            ax.scatter(sub.loc[m, "_x"], sub.loc[m, "_y"], s=22, alpha=0.75,
                       color=cmap(i), label=c)
        ax.legend(title=color, fontsize=8)
    else:
        ax.scatter(sub["_x"], sub["_y"], s=22, alpha=0.75, color=_PALETTE["scatter"])
    slope = intercept = r2 = None
    if sub["_x"].nunique() > 1 and sub["_y"].nunique() > 1:
        k, b = np.polyfit(sub["_x"], sub["_y"], 1)
        xs = np.linspace(float(sub["_x"].min()), float(sub["_x"].max()), 50)
        ax.plot(xs, k * xs + b, color="#4c4c4c", linestyle="--", linewidth=1)
        ss_res = float(((sub["_y"] - (k * sub["_x"] + b)) ** 2).sum())
        ss_tot = float(((sub["_y"] - sub["_y"].mean()) ** 2).sum())
        r2 = round(1 - ss_res / ss_tot, 4) if ss_tot else None
        slope, intercept = round(float(k), 6), round(float(b), 6)
    if color_role == "categorical":
        rationale = "scatter：两连续变量的关系，categorical 作第三维着色（x=连续，y=连续，color=分类）"
    else:
        rationale = "scatter：两连续变量的关系（x=连续，y=连续）"
    return _finalize_fig(fig, spec, x, y, source), rationale, {"slope": slope, "intercept": intercept, "r2": r2}


def _chart_box(df, spec, source):
    x, y = spec.get("x"), spec.get("y")
    if x not in df.columns or y not in df.columns:
        raise ValueError("x/y 列不存在")
    sub = pd.DataFrame({"_x": df[x].astype(str), "_y": _num(df, y)}).dropna()
    cats = sorted(sub["_x"].unique())
    data = [sub.loc[sub["_x"] == c, "_y"].values for c in cats]
    fig, ax = plt.subplots(figsize=(6, 4))
    bp = ax.boxplot(data, labels=cats, patch_artist=True, showfliers=True)
    for patch in bp["boxes"]:
        patch.set_facecolor(_PALETTE["box"])
        patch.set_alpha(0.7)
    ax.set_ylabel(y)
    axis_labels = y
    rationale = "box：分类 x 下连续 y 的分布与离群点比较（x=分类/categorical，y=连续/continuous）"
    return _finalize_fig(fig, spec, x, y, source), rationale


def _chart_line(df, spec, source):
    x, y = spec.get("x"), spec.get("y")
    if x not in df.columns or y not in df.columns:
        raise ValueError("x/y 列不存在")
    sub = pd.DataFrame({"_x": df[x].astype(str), "_y": _num(df, y)}).dropna()
    sub = sub.sort_values("_x")
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot(sub["_x"].values, sub["_y"].values, marker="o", color=_PALETTE["line"])
    ax.tick_params(axis="x", rotation=45)
    rationale = "line：有序 x（时间/序数）上连续 y 的趋势（x=有序/ordinal，y=连续/continuous）"
    return _finalize_fig(fig, spec, x, y, source), rationale


def _chart_heatmap(df, spec, source):
    cols = spec.get("variables") or spec.get("columns") or list(df.columns)
    num_cols = [c for c in cols if c in df.columns and _num(df, c).notna().sum() > 1]
    if len(num_cols) < 2:
        raise ValueError("需要至少 2 个数值列才能画热力图")
    sub = df[num_cols].apply(pd.to_numeric, errors="coerce")
    cm = sub.corr(min_periods=2)
    fig, ax = plt.subplots(figsize=(0.6 * len(num_cols) + 2, 0.5 * len(num_cols) + 1.5))
    im = ax.imshow(cm.values, cmap="coolwarm", vmin=-1, vmax=1)
    ax.set_xticks(range(len(cm)))
    ax.set_xticklabels([str(c) for c in cm.columns], rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(len(cm)))
    ax.set_yticklabels([str(c) for c in cm.index], fontsize=8)
    fig.colorbar(im, ax=ax, shrink=0.8)
    for i in range(len(cm)):
        for j in range(len(cm)):
            v = cm.iloc[i, j]
            ax.text(j, i, "%.2f" % (0.0 if pd.isna(v) else v), ha="center",
                    va="center", fontsize=7, color="white" if abs(v) > 0.6 else "black")
    rationale = "heatmap：连续变量两两 Pearson 相关矩阵（多连续变量）"
    return _finalize_fig(fig, spec, "", "", source), rationale


def build_chart(df, spec, source=""):
    """按 spec 构建一张图，返回 (fig, methodology dict)。"""
    ctype = spec.get("chart_type")
    if ctype not in _CHART_TYPES:
        raise ValueError("不支持的图表类型 %s（可选 %s）" % (ctype, "/".join(_CHART_TYPES)))
    x_role = _col_role(df, spec.get("x"))
    y_role = _col_role(df, spec.get("y")) if spec.get("y") else None
    extra = {}
    if ctype == "bar":
        fig, rationale = _chart_bar(df, spec, source)
    elif ctype == "histogram":
        fig, rationale = _chart_hist(df, spec, source)
    elif ctype == "scatter":
        fig, rationale, extra = _chart_scatter(df, spec, source)
    elif ctype == "box":
        fig, rationale = _chart_box(df, spec, source)
    elif ctype == "line":
        fig, rationale = _chart_line(df, spec, source)
    elif ctype == "heatmap":
        fig, rationale = _chart_heatmap(df, spec, source)
    methodology = {"chart_type": ctype, "title": spec.get("title"),
                   "x": spec.get("x"), "x_type": x_role,
                   "y": spec.get("y"), "y_type": y_role,
                   "color": spec.get("color"), "rationale": rationale}
    methodology.update(extra)
    return fig, methodology


def _default_charts(extracted):
    """没有 Agent 方案时的确定性默认图（保证 export 不空转）。"""
    specs = []
    for t in extracted.get("tables") or []:
        name = t.get("name")
        num, cat = [], []
        for c in t.get("columns") or []:
            k = c.get("kind")
            if k in ("numeric", "numeric_str"):
                num.append(c["name"])
            elif k == "categorical":
                cat.append(c["name"])
        if not num:
            continue
        if cat:
            specs.append({"table": name, "chart_type": "box", "x": cat[0],
                          "y": num[0], "title": "%s by %s" % (num[0], cat[0])})
        specs.append({"table": name, "chart_type": "histogram", "x": num[0],
                      "title": "distribution of %s" % num[0]})
        if len(num) >= 2:
            specs.append({"table": name, "chart_type": "scatter", "x": num[0],
                          "y": num[1], "title": "%s vs %s" % (num[1], num[0]),
                          "color": cat[0] if cat else None})
    return specs


# ---------------------------------------------------------------------------
# 子命令
# ---------------------------------------------------------------------------
def cmd_scan(args):
    work = _work(args)
    out = _out(args)
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    case_id, fields, case = cu.load_case(args.case)
    data_io.write_json(os.path.join(work, "contract.json"),
                       {"case_id": case_id, "fields": fields, "case": case})
    mat = os.path.join(os.path.dirname(args.case), "materials") \
        if os.path.basename(args.case) == "case.json" else args.case
    mat = os.environ.get("INPUT_DIR", mat)
    ext = data_io.scan_directory(mat)
    manifest, perr = data_io.persist_raw_tables(mat, work)
    ext["case_id"] = case_id
    ext["contract_fields"] = fields
    ext["output_contract"] = case.get("output_contract") or {}
    ext["manifest"] = manifest
    ext["persist_errors"] = perr
    data_io.write_json(os.path.join(work, "extracted.json"), ext)
    data_io.write_text(os.path.join(work, "case_id.txt"), case_id)
    print(json.dumps({"ok": True, "case_id": case_id, "files": len(ext["files"]),
                      "tables": len(ext["tables"]), "documents": len(ext.get("documents", [])),
                      "contract_fields": fields}, ensure_ascii=False))
    return 0


def cmd_verify(args):
    work = _work(args)
    cont = data_io.read_json(os.path.join(work, "contract.json"), {})
    fields = cont.get("fields", [])
    analysis = _load_analysis(args.input, work) or {}
    acontract = dict(analysis.get("contract") or {})
    rich_default = {"charts": [], "figure_files": [], "chart_methodology": []}
    missing = []
    for f in fields:
        if f not in acontract and f not in rich_default:
            missing.append(f)
    covered = [{"field": f, "covered": f not in missing,
                "note": "" if f not in missing else "缺 %s" % f} for f in fields]
    print(json.dumps({"ok": len(missing) == 0, "fail_count": len(missing),
                      "missing": missing, "contract_check": covered}, ensure_ascii=False))
    return 0 if not missing else 1


def cmd_export(args):
    work = _work(args)
    out = _out(args)
    os.makedirs(out, exist_ok=True)
    cont = data_io.read_json(os.path.join(work, "contract.json"), {})
    fields = cont.get("fields", [])
    extracted = data_io.read_json(os.path.join(work, "extracted.json"), {})
    manifest = extracted.get("manifest", [])
    analysis = _load_analysis(args.input, work) or {}
    acontract = dict(analysis.get("contract") or {})
    gaps = list(analysis.get("gaps") or [])

    tables = {}
    load_notes = []
    for entry in manifest:
        try:
            tables[entry.get("name")] = data_io.load_manifest_table(entry)
        except Exception as e:
            load_notes.append("表 %s 读取失败：%s" % (entry.get("name"), e))

    aspec = analysis.get("analysis") or {}
    specs = aspec.get("charts") or []
    if not specs:
        specs = _default_charts(extracted)
    _setup_mpl()

    charts_out, figure_files, methodology = [], [], []
    for i, spec in enumerate(specs):
        tname = spec.get("table")
        if tname not in tables:
            charts_out.append({"title": spec.get("title"), "chart_type": spec.get("chart_type"),
                               "table": tname, "status": "error",
                               "error": "表 %s 未读取到（材料未提供或解析失败）" % tname})
            continue
        source = spec.get("source") or tname
        try:
            fig, meth = build_chart(tables[tname], spec, source=source)
        except Exception as e:
            charts_out.append({"title": spec.get("title"), "chart_type": spec.get("chart_type"),
                               "table": tname, "status": "error", "error": str(e)})
            continue
        stem = "fig_%02d_%s" % (i, _slug(spec.get("title") or spec.get("chart_type")))
        svg, png = stem + ".svg", stem + ".png"
        try:
            fig.savefig(os.path.join(out, svg), format="svg", bbox_inches="tight")
            fig.savefig(os.path.join(out, png), format="png", dpi=120, bbox_inches="tight")
        except Exception as e:
            charts_out.append({"chart_type": spec.get("chart_type"), "table": tname,
                               "status": "error", "error": "导出失败：%s" % e})
            plt.close(fig)
            continue
        plt.close(fig)
        figure_files.append({"file": svg, "format": "svg"})
        figure_files.append({"file": png, "format": "png"})
        charts_out.append({"title": spec.get("title"), "chart_type": spec.get("chart_type"),
                           "table": tname, "x": spec.get("x"), "y": spec.get("y"),
                           "color": spec.get("color"), "svg": svg, "png": png,
                           "source": source, "status": "ok"})
        methodology.append(meth)

    rich = {
        "charts": charts_out,
        "figure_files": figure_files,
        "chart_methodology": methodology,
        "chart_count": len([c for c in charts_out if c.get("status") == "ok"]),
    }
    result = {"status": "ok" if methodology else "partial",
              "summary": analysis.get("summary", ""),
              "sources": [{"type": m.get("kind") or "table", "name": m.get("name"),
                           "file": m.get("rel"), "path": m.get("csv")} for m in manifest],
              "uncertainty": list(analysis.get("uncertainty") or []), "gaps": gaps,
              "notes": load_notes, "artifacts": [f["file"] for f in figure_files]}
    for f in fields:
        val = acontract.get(f)
        if val in (None, "", [], {}):
            val = rich.get(f)
        if val in (None, "", [], {}):
            val = "未报告（材料未提供 %s）" % f
            gaps.append({"field": f, "reason": "材料/分析未覆盖"})
        result[f] = val
    for k, v in rich.items():
        result.setdefault(k, v)
    cu.finalize(result, cont, out)
    print(json.dumps({"ok": True, "result": os.path.join(out, "result.json"),
                      "artifacts": result["artifacts"]}, ensure_ascii=False,
                     default=str))
    return 0


# ---------------------------------------------------------------------------
# selftest（demo 材料）
# ---------------------------------------------------------------------------
def _demo_analyze(extracted):
    specs = []
    for t in extracted.get("tables", []):
        tname = t.get("name")
        num, cat = [], []
        for c in t.get("columns", []):
            k = c.get("kind")
            if k in ("numeric", "numeric_str"):
                num.append(c["name"])
            elif k == "categorical":
                cat.append(c["name"])
        if not num:
            continue
        if len(num) >= 2:
            specs.append({"table": tname, "chart_type": "scatter", "x": num[0], "y": num[1],
                          "color": cat[0] if cat else None,
                          "title": "%s vs %s" % (num[1], num[0])})
        if cat:
            specs.append({"table": tname, "chart_type": "box", "x": cat[0], "y": num[0],
                          "title": "%s by %s" % (num[0], cat[0])})
        specs.append({"table": tname, "chart_type": "histogram", "x": num[0],
                      "title": "distribution of %s" % num[0]})
    return {
        "case_id": extracted.get("case_id"),
        "task_type": "viz",
        "summary": "离线自检生成的示例可视化方案（仅验证链，不冒充正式结果）。",
        "analysis": {"charts": specs},
        "contract": {},
    }


def cmd_selftest(args):
    skill = data_io.resolve_skill_dir(args.skill_dir)
    demo = os.path.join(skill, "demo")
    demo_work = args.work or os.path.join(demo, "work")
    demo_out = args.output or os.path.join(demo, "output")
    import shutil
    if os.path.isdir(demo_work):
        shutil.rmtree(demo_work)
    if os.path.isdir(demo_out):
        shutil.rmtree(demo_out)
    os.makedirs(demo_work, exist_ok=True)
    os.makedirs(demo_out, exist_ok=True)
    case_file = os.path.join(demo, "case.json")
    if not os.path.isfile(case_file):
        print("FAIL - demo/case.json 缺失")
        return 1

    # 1) scan
    ns = argparse.Namespace(case=case_file, work=demo_work, output=demo_out,
                            input=None, skill_dir=skill)
    if cmd_scan(ns) != 0:
        print("FAIL - scan")
        return 1
    print("PASS - scan")

    # 2) 生成示例 analysis.json
    extracted = data_io.read_json(os.path.join(demo_work, "extracted.json"), {})
    analysis = _demo_analyze(extracted)
    analysis_path = os.path.join(demo_work, "analysis.json")
    data_io.write_json(analysis_path, analysis)

    # 3) verify
    nv = argparse.Namespace(case=case_file, work=demo_work, output=demo_out, input=analysis_path)
    if cmd_verify(nv) != 0:
        print("FAIL - verify")
        return 1
    print("PASS - verify")

    # 4) export
    ne = argparse.Namespace(case=case_file, work=demo_work, output=demo_out, input=analysis_path)
    if cmd_export(ne) != 0:
        print("FAIL - export")
        return 1
    print("PASS - export")

    # 5) 校验契约覆盖 + status
    cont = data_io.read_json(os.path.join(demo_work, "contract.json"), {})
    fields = cont.get("fields", [])
    result = data_io.read_json(os.path.join(demo_out, "result.json"), {})
    miss = cu.missing_fields(result, fields)
    print("PASS - contract_coverage" if not miss else "FAIL - missing fields: %s" % miss)
    print("PASS - status_valid" if result.get("status") in ("ok", "partial")
          else "FAIL - status invalid")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="viz.py")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("scan", "verify", "export", "selftest"):
        p = sub.add_parser(name)
        p.add_argument("--skill-dir", default=None)
        p.add_argument("--case", default="")
        p.add_argument("--input", default="")
        p.add_argument("--work", default="")
        p.add_argument("--output", default="")
    args = ap.parse_args(argv)
    if args.cmd is None:
        ap.print_help()
        return 2
    return {"scan": cmd_scan, "verify": cmd_verify,
            "export": cmd_export, "selftest": cmd_selftest}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())