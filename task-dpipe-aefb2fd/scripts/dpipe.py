#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
dpipe.py — 多步骤数据分析 Agent Skill 主脚本（agent-6aefb2fd）。

四子命令：scan / verify / export / selftest（契约同 README §3）。
职责：把一条分析任务从原始表推进到可交回的报告，按
  导入 → 核对字段 → 清洗 → 统计 → 出图 → 写报告
六段编排，每步留痕(step_log)，最终一份整合报告(final_report mạd + 图)。
脚本只做确定性计算；各步骤的策略由 Agent 决定并写入 analysis.json。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import data_io          # noqa: E402
import contract_utils as cu  # noqa: E402

try:
    import numpy as np
    import pandas as pd
    from scipy import stats as st
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except Exception:  # pragma: no cover
    np = pd = st = plt = None

_DEFAULT_SENTINELS = ["", "NA", "N/A", "na", "n/a", "NaN", "nan", "NULL", "null",
                      "None", "-999", "-9999", "未检测", "未检出", "缺失", "—", "-", "N.D."]


# ---------------------------------------------------------------------------
# 确定性统计引擎（与 dstat 同口径）
# ---------------------------------------------------------------------------
def _to_num(s, sentinels=None):
    sentinels = set(sentinels or _DEFAULT_SENTINELS)

    def f(v):
        t = str(v).strip()
        if t in sentinels:
            return np.nan
        t = t.replace(",", "")
        try:
            return float(t)
        except ValueError:
            return np.nan
    return pd.to_numeric(s.apply(f), errors="coerce")


def clean_for_stats(df, spec):
    df = df.copy()
    notes = []
    n0 = int(len(df))
    if spec.get("drop_duplicates", True):
        mask = df.duplicated(keep="first")
        df = df[~mask].reset_index(drop=True)
        notes.append("整行去重(保留首条)：%d→%d" % (n0, len(df)))
    sentinels = spec.get("sentinel_values") or _DEFAULT_SENTINELS
    num_cols = list(spec.get("numeric_columns") or [])
    for c in (num_cols or [c for c in df.columns]):
        if c in df.columns:
            df[c] = _to_num(df[c], sentinels)
    out_mode = spec.get("outliers", "keep")
    for c in (num_cols or [c for c in df.columns]):
        if c not in df.columns or not pd.api.types.is_numeric_dtype(df[c]):
            continue
        q1, q3 = df[c].quantile(0.25), df[c].quantile(0.75)
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        n_out = int(((df[c] < lo) | (df[c] > hi)).sum())
        if out_mode == "winsorize" and n_out:
            df[c] = df[c].clip(lo, hi)
            notes.append("%s: winsorize(%.4g,%.4g) 处理 %d 个极值" % (c, lo, hi, n_out))
        elif out_mode == "remove" and n_out:
            df = df[(df[c] >= lo) & (df[c] <= hi)].reset_index(drop=True)
            notes.append("%s: 按 IQR 剔除 %d 个极值" % (c, n_out))
        elif n_out:
            notes.append("%s: 检出 %d 个 IQR 极值(保留,仅统计时按需排除)" % (c, n_out))
    return df, notes


def _describe_num(s):
    s = pd.to_numeric(s, errors="coerce").dropna()
    if len(s) == 0:
        return {"n": 0, "missing": 0}
    out = {"n": int(len(s)), "missing": 0, "mean": round(float(s.mean()), 6),
           "median": round(float(s.median()), 6), "std": round(float(s.std(ddof=1)), 6),
           "min": round(float(s.min()), 6), "max": round(float(s.max()), 6),
           "q1": round(float(s.quantile(0.25)), 6), "q3": round(float(s.quantile(0.75)), 6),
           "iqr": round(float(s.quantile(0.75) - s.quantile(0.25)), 6)}
    out["skewness"] = round(float(s.skew()), 6)
    out["kurtosis"] = round(float(s.kurt()), 6)
    if len(s) >= 2:
        out["ci95_mean"] = [round(float(x), 6) for x in
                            st.t.interval(0.95, len(s) - 1, float(s.mean()), float(st.sem(s)))]
    else:
        out["ci95_mean"] = None
    return out


def descriptive(df, numeric_cols=None, categorical_cols=None, cat_top=5):
    numeric_cols = numeric_cols or [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    numeric_cols = [c for c in numeric_cols if c in df.columns]
    cat = {}
    for c in (categorical_cols or []):
        if c in df.columns:
            vc = df[c].astype(str).value_counts(dropna=False)
            cat[c] = [{"value": str(k), "n": int(v)} for k, v in vc.head(cat_top).items()]
    nums = {}
    for c in numeric_cols:
        nums[c] = _describe_num(df[c])
        nums[c]["missing"] = int(df[c].isna().sum())
    return {"numeric": nums, "categorical": cat, "n_rows": int(len(df))}


def _normality(groups):
    res = []
    for i, g in enumerate(groups):
        g = pd.to_numeric(pd.Series(g), errors="coerce").dropna()
        if len(g) < 3:
            res.append({"group": i, "n": int(len(g)), "shapiro": None})
            continue
        W, p = st.shapiro(g.values.astype(float))
        res.append({"group": i, "n": int(len(g)), "shapiro_W": round(float(W), 6),
                    "shapiro_p": round(float(p), 6)})
    return res


def effect_size_two(g1, g2, method="cohens_d"):
    g1 = pd.to_numeric(pd.Series(g1), errors="coerce").dropna().astype(float)
    g2 = pd.to_numeric(pd.Series(g2), errors="coerce").dropna().astype(float)
    n1, n2 = len(g1), len(g2)
    if n1 == 0 or n2 == 0:
        return {"effect_size": None, "measure": "n/a"}
    if method == "cohens_d":
        sp = np.sqrt(((n1 - 1) * g1.var(ddof=1) + (n2 - 1) * g2.var(ddof=1)) / (n1 + n2 - 2))
        d = (g1.mean() - g2.mean()) / sp if sp else 0.0
        return {"effect_size": round(float(d), 6), "measure": "Cohen's d"}
    if method in ("cliff_delta", "cliff's delta"):
        delta = sum(1 if a > b else (-1 if a < b else 0) for a in g1 for b in g2) / (n1 * n2)
        return {"effect_size": round(float(delta), 6), "measure": "Cliff's delta"}
    U, p = st.mannwhitneyu(g1, g2, alternative="two-sided")
    return {"effect_size": round(float(2 * U / (n1 * n2) - 1), 6), "measure": "rank-biserial r"}


def effect_size_anova(groups, stat):
    allv = np.concatenate([np.asarray(g, dtype=float) for g in groups])
    grand = allv.mean()
    ss_between = sum(len(g) * (np.mean(g) - grand) ** 2 for g in groups)
    ss_total = sum((allv - grand) ** 2)
    return {"effect_size": round(float(ss_between / ss_total), 6) if ss_total else 0.0,
            "measure": "eta-squared (η²)"}


def effect_size_kruskal(groups, H):
    allv = np.concatenate([np.asarray(g, dtype=float) for g in groups])
    n, k = len(allv), len(groups)
    eps = (H - k + 1) / (n - k) if n > k else None
    return {"effect_size": round(float(eps), 6) if eps is not None else None,
            "measure": "epsilon-squared (ε²)"}


def _correct_pvals(pvals, method):
    pvals = np.asarray(pvals, dtype=float)
    if method in ("none", None) or len(pvals) == 0:
        return pvals
    if method == "bonferroni":
        return np.minimum(pvals * len(pvals), 1.0)
    return _fdr(pvals, method)


def _fdr(pvals, method):
    from numpy import argsort, sort
    m = len(pvals)
    if m == 0:
        return pvals
    pvals = np.asarray(pvals, dtype=float)
    idx = argsort(pvals)
    s = sort(pvals)
    adj = np.empty(m)
    if method == "holm":
        for i in range(m):
            adj[idx[i]] = min(1.0, max((m - i) * s[i], 0.0))
        for i in range(1, m):
            if adj[idx[i]] < adj[idx[i - 1]]:
                adj[idx[i]] = adj[idx[i - 1]]
        return adj
    prev = 1.0
    for i in range(m - 1, -1, -1):
        cur = min(1.0, s[i] * m / (i + 1))
        cur = min(cur, prev)
        prev = cur
        adj[idx[i]] = cur
    return adj


def run_group_comparison(df, numeric, group, pairs=None, effect="cohens_d", correction="none"):
    sub = df[[numeric, group]].copy()
    sub[numeric] = pd.to_numeric(sub[numeric], errors="coerce")
    sub = sub.dropna().reset_index(drop=True)
    uniq = sorted(pd.unique(sub[group].astype(str)), key=lambda x: x)
    groups, gnames = [], []
    for g in uniq:
        vals = sub.loc[sub[group].astype(str) == g, numeric].dropna().values.astype(float)
        if len(vals) > 0:
            groups.append(vals)
            gnames.append(g)
    if len(groups) < 2:
        return [], "样本组数不足 2"
    norm = _normality(groups)
    all_normal = all(r.get("shapiro_p") is None or r["shapiro_p"] >= 0.05 for r in norm)
    k = len(groups)
    homo = None
    if k >= 2 and all(len(g) >= 2 for g in groups):
        W, p = st.levene(*[g.astype(float) for g in groups])
        homo = {"levene_W": round(float(W), 6), "levene_p": round(float(p), 6)}
    out = []
    if k == 2:
        g1, g2 = groups[0].astype(float), groups[1].astype(float)
        if all_normal and (homo is None or homo["levene_p"] >= 0.05):
            t, p = st.ttest_ind(g1, g2, equal_var=True)
            stat = {"test": "independent t-test (equal var)", "t": round(float(t), 6),
                    "df": int(len(g1) + len(g2) - 2), "p_value": round(float(p), 8)}
        elif all_normal:
            t, p = st.ttest_ind(g1, g2, equal_var=False)
            stat = {"test": "Welch t-test (unequal var)", "t": round(float(t), 6),
                    "p_value": round(float(p), 8)}
        else:
            U, p = st.mannwhitneyu(g1, g2, alternative="two-sided")
            stat = {"test": "Mann-Whitney U", "U": round(float(U), 3),
                    "p_value": round(float(p), 8)}
        eff_measure = effect if all_normal else "cliff_delta"
        stat.update(effect_size_two(g1, g2, eff_measure))
        out.append({"comparison": "%s vs %s" % (gnames[0], gnames[1]), "group": group,
                    "numeric": numeric, "n1": int(len(g1)), "n2": int(len(g2)), **stat})
    else:
        if all_normal and (homo is None or homo["levene_p"] >= 0.05):
            F, p = st.f_oneway(*[g.astype(float) for g in groups])
            stat = {"test": "one-way ANOVA", "F": round(float(F), 6),
                    "df_between": int(k - 1),
                    "df_within": int(sum(len(g) for g in groups) - k),
                    "p_value": round(float(p), 8)}
            stat.update(effect_size_anova(groups, F))
            head = "ANOVA omnibus"
        else:
            H, p = st.kruskal(*[g.astype(float) for g in groups])
            stat = {"test": "Kruskal-Wallis H", "H": round(float(H), 6),
                    "p_value": round(float(p), 8)}
            stat.update(effect_size_kruskal(groups, H))
            head = "Kruskal-Wallis omnibus"
        out.append({"comparison": head, "group": group, "numeric": numeric,
                    "n_groups": int(k), "n_total": int(sum(len(g) for g in groups)), **stat})
        if pairs is None:
            from itertools import combinations
            pairs = list(combinations(range(k), 2))
        pvals = []
        for a, b in pairs:
            ga, gb = groups[a].astype(float), groups[b].astype(float)
            if all_normal:
                t, p = st.ttest_ind(ga, gb, equal_var=(homo is not None and homo["levene_p"] >= 0.05))
                pw = {"test": "t-test", "statistic": round(float(t), 6), "p_value": round(float(p), 8)}
            else:
                U, p = st.mannwhitneyu(ga, gb, alternative="two-sided")
                pw = {"test": "Mann-Whitney U", "statistic": round(float(U), 3), "p_value": round(float(p), 8)}
            pw_eff = effect if all_normal else "cliff_delta"
            pw.update(effect_size_two(ga, gb, pw_eff))
            pw["comparison"] = "%s vs %s" % (gnames[a], gnames[b])
            pw["group"] = group
            pw["numeric"] = numeric
            pw["n1"] = int(len(ga))
            pw["n2"] = int(len(gb))
            pvals.append(p)
            out.append(pw)
        adj = _correct_pvals(pvals, correction)[:len(pvals)]
        pair_idx = 1
        for r in out[1:]:
            if "correction" not in r:
                r["p_adjusted"] = round(float(adj[pair_idx - 1]), 8) if pair_idx - 1 < len(adj) else r["p_value"]
                pair_idx += 1
                r["correction"] = correction
    out[0]["normality"] = norm
    out[0]["homogeneity"] = homo
    return out, None


def run_correlation(df, variables, method="pearson", correction="none"):
    from itertools import combinations
    df = df.copy()
    for c in variables:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    rows, pvals = [], []
    for a, b in combinations(variables, 2):
        sub = df[[a, b]].dropna()
        n = int(len(sub))
        if n < 3:
            rows.append({"pair": [a, b], "n": n, "method": method, "r": None,
                         "p_value": None, "ci95": None, "note": "样本不足"})
            continue
        x, y = sub[a].astype(float), sub[b].astype(float)
        if method == "pearson":
            r, p = st.pearsonr(x, y)
            ci = _pearson_ci(r, n)
        elif method == "spearman":
            r, p = st.spearmanr(x, y)
            ci = None
        else:
            r, p = st.kendalltau(x, y)
            ci = None
        rows.append({"pair": [a, b], "n": n, "method": method, "r": round(float(r), 6),
                     "p_value": round(float(p), 8), "ci95": ci})
        pvals.append(p)
    adj = _correct_pvals(pvals, correction)
    for i, r in enumerate(rows):
        if r.get("p_value") is not None:
            r["p_adjusted"] = round(float(adj[i]), 8) if correction != "none" else None
            r["correction"] = correction
    return rows


def _pearson_ci(r, n):
    import math
    if n <= 3 or abs(r) >= 1:
        return None
    z = math.atanh(r)
    se = 1 / math.sqrt(n - 3)
    return [round(float(math.tanh(z - 1.96 * se)), 6), round(float(math.tanh(z + 1.96 * se)), 6)]


# ---------------------------------------------------------------------------
# 出图（简化，图表类型匹配连续/分类）
# ---------------------------------------------------------------------------
def _setup_mpl():
    if plt is None:
        return
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "SimHei", "Microsoft YaHei", "Arial Unicode MS"]
    plt.rcParams["axes.unicode_minus"] = False


def _slug(s):
    keep = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
    return "".join(ch if ch in keep else "_" for ch in str(s))[:40] or "chart"


def _make_box(df, num, group, source=""):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    cats = sorted(pd.unique(df[group].astype(str)))
    data = [df.loc[df[group].astype(str) == c, num].dropna().astype(float).values for c in cats]
    ax.boxplot(data, showfliers=True)
    ax.set_xticks(range(1, len(cats) + 1))
    ax.set_xticklabels([str(c)[:20] for c in cats], rotation=20, ha="right")
    ax.set_xlabel(str(group))
    ax.set_ylabel(str(num))
    ax.set_title("%s by %s" % (num, group))
    if source:
        fig.text(0.01, 0.01, "source: %s" % source, fontsize=7, color="gray")
    fig.tight_layout()
    methodology = {"chart_type": "box", "x": group, "y": num,
                   "rationale": "分类变量(%s)×连续变量(%s)：箱线图展示分布/离群点" % (group, num),
                   "x_type": "categorical", "y_type": "continuous"}
    return fig, methodology


def _make_scatter(df, x, y, source="", color=None):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    if color and color in df.columns:
        for c in sorted(pd.unique(df[color].astype(str))):
            m = df[color].astype(str) == c
            ax.scatter(df.loc[m, x], df.loc[m, y], label=str(c)[:20], s=30, alpha=0.8)
        ax.legend(title=color, fontsize=8)
    else:
        ax.scatter(df[x], df[y], s=30, alpha=0.8)
    # 线性拟合(仅当两列均数值)
    sub = pd.concat([pd.to_numeric(df[x], errors="coerce"),
                     pd.to_numeric(df[y], errors="coerce")], axis=1).dropna()
    r2 = None
    if len(sub) >= 3:
        slope, intercept = np.polyfit(sub[x].astype(float), sub[y].astype(float), 1)
        xs = np.linspace(sub[x].min(), sub[x].max(), 50)
        ax.plot(xs, slope * xs + intercept, color="red", lw=1, alpha=0.8)
        r2 = float(np.corrcoef(sub[x].astype(float), sub[y].astype(float))[0, 1] ** 2)
    ax.set_xlabel(str(x))
    ax.set_ylabel(str(y))
    ax.set_title("%s vs %s%s" % (y, x, "  (R²≈%.3f)" % r2 if r2 is not None else ""))
    if source:
        fig.text(0.01, 0.01, "source: %s" % source, fontsize=7, color="gray")
    fig.tight_layout()
    methodology = {"chart_type": "scatter", "x": x, "y": y, "color": color,
                   "rationale": "连续变量(%s)×连续变量(%s)：散点图 + 线性拟合查看关系" % (x, y),
                   "x_type": "continuous", "y_type": "continuous", "r2": r2}
    return fig, methodology


# ---------------------------------------------------------------------------
# 子命令
# ---------------------------------------------------------------------------
def _work(args):
    return args.work or os.environ.get("WORK_DIR") or "/app/work"


def _out(args):
    return args.output or os.environ.get("OUT_DIR") or "/app/output"


def _load_analysis(path, work, name="analysis.json"):
    if path and os.path.isfile(path):
        return data_io.read_json(path)
    p2 = os.path.join(work, name)
    return data_io.read_json(p2) if os.path.isfile(p2) else None


def cmd_scan(args):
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
    data_io.write_json(os.path.join(work, "extracted.json"), ext)
    data_io.write_text(os.path.join(work, "case_id.txt"), case_id)
    data_io.write_json(os.path.join(work, "contract.json"),
                       {"case_id": case_id, "fields": fields,
                        "output_contract": case.get("output_contract") or {}})
    print(json.dumps({"ok": True, "case_id": case_id, "files": len(ext["files"]),
                      "tables": len(ext["tables"]), "documents": len(ext.get("documents", [])),
                      "contract_fields": fields}, ensure_ascii=False))
    return 0


def cmd_verify(args):
    work = _work(args)
    cont = data_io.read_json(os.path.join(work, "contract.json"), {})
    fields = cont.get("fields", [])
    analysis = _load_analysis(args.input, work) or {}
    rich_fields = {"final_report", "step_log", "analysis_summary"}
    missing = [f for f in fields
               if (analysis.get("contract") or {}).get(f) in (None, "", [], {})
               and f not in rich_fields]
    checks = [{"field": f,
               "covered": (analysis.get("contract") or {}).get(f) not in (None, "", [], {})
                          or f in rich_fields,
               "note": ""} for f in fields]
    warnings = []
    if not analysis.get("analysis"):
        warnings.append("analysis.json 缺 analysis 段；pipeline 将按缺省策略运行")
    r = {"ok": len(missing) == 0, "fail_count": len(missing), "missing": missing,
         "contract_check": checks, "warnings": warnings}
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r["ok"] else 1


def _render_final_md(summary, step_log, desc_all, comparisons, correlations, notes, figures):
    L = ["# 多步数据分析报告", ""]
    if summary:
        L += [summary, ""]
    L += ["## 执行步骤", ""]
    for step in step_log:
        L.append("- **%s** [%s] %s" % (step.get("step"), step.get("status"), step.get("detail") or ""))
    L += ["", "## 数据处置", ""]
    if notes:
        L += ["- " + n for n in notes] + [""]
    else:
        L += ["（无处置记录）", ""]
    for tname, desc in (desc_all or {}).items():
        L += ["## 描述统计 · 表 %s" % tname, "", "样本量 n=%d。" % desc.get("n_rows", 0), ""]
        L += ["| 变量 | n | 缺失 | mean | median | std | min | max | 95%CI(mean) |",
              "|-|-|-|-|-|-|-|-|-|"]
        for c, s in (desc.get("numeric") or {}).items():
            ci = s.get("ci95_mean")
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" %
                     (c, s.get("n"), s.get("missing"), s.get("mean"), s.get("median"),
                      s.get("std"), s.get("min"), s.get("max"),
                      ("[%s, %s]" % (ci[0], ci[1])) if ci else "-"))
        if desc.get("categorical"):
            L += ["", "### 分类变量分布", ""]
            for c, vc in desc["categorical"].items():
                L.append("**%s**: " % c + ", ".join("%s(n=%d)" % (x["value"], x["n"]) for x in vc))
    if comparisons:
        L += ["", "## 组间比较", ""]
        for r in comparisons:
            L.append("- %s | 检验=%s | n=%s | 统计量=%s | p=%s%s | 效应量=%s" %
                     (r.get("comparison"), r.get("test"),
                      r.get("n_groups", "%s/%s" % (r.get("n1", "?"), r.get("n2", "?"))),
                      next((r[k] for k in ("t", "F", "U", "H", "statistic") if k in r), "-"),
                      r.get("p_value"),
                      (" | p_adj=%s" % r["p_adjusted"]) if r.get("p_adjusted") is not None else "",
                      r.get("effect_size")))
    if correlations:
        L += ["", "## 相关性分析", ""]
        for r in correlations:
            L.append("- %s × %s | %s | n=%d | r=%s | p=%s" %
                     (r["pair"][0], r["pair"][1], r["method"], r["n"], r["r"], r["p_value"]))
    if figures:
        L += ["", "## 图件", ""]
        for f in figures:
            L.append("- %s (%s)" % (f.get("file"), f.get("chart_type")))
    L += ["", "## 口径与限制", "",
          "± 为 95% 置信区间(均值)；p<0.05 记为统计显著（非临床/实际显著）；",
          "效应量参考：Cohen's d 0.2/0.5/0.8 小/中/大；η² 0.01/0.06/0.14 小/中/大；",
          "本报告数字由脚本确定性计算，与 result.json 一一对应，可据日志复跑。"]
    return "\n".join(L)


def cmd_export(args):
    work = _work(args)
    out = _out(args)
    os.makedirs(out, exist_ok=True)
    cont = data_io.read_json(os.path.join(work, "contract.json"), {})
    fields = cont.get("fields", [])
    extracted = data_io.read_json(os.path.join(work, "extracted.json"), {})
    manifest = extracted.get("manifest", [])
    analysis = _load_analysis(args.input, work) or {}
    aspec = analysis.get("analysis") or {}
    acontract = dict(analysis.get("contract") or {})
    gaps = list(analysis.get("gaps") or [])

    profile_by_name = {}
    for t in extracted.get("tables") or []:
        profile_by_name[t.get("name")] = {c.get("name"): c.get("kind")
                                          for c in t.get("columns") or [] if c.get("name")}

    _setup_mpl()
    step_log = []
    tables, desc_all, comps_all, corr_all, notes_all, figures = {}, {}, [], [], [], []

    # 步骤 1 导入
    for entry in manifest:
        try:
            tables[entry.get("name")] = data_io.load_manifest_table(entry)
            step_log.append({"step": "import", "status": "ok",
                             "detail": "读取表 %s (%d 行 × %d 列)" %
                             (entry.get("name"), len(tables[entry.get("name")]),
                              tables[entry.get("name")].shape[1]),
                             "source": entry.get("rel") or entry.get("csv")})
        except Exception as e:
            step_log.append({"step": "import", "status": "error",
                             "detail": "表 %s 读取失败：%s" % (entry.get("name"), e)})
    if not tables:
        step_log.append({"step": "import", "status": "error", "detail": "无可读数据表"})

    # 步骤 2 核对字段
    for tname, df in tables.items():
        kinds = profile_by_name.get(tname, {})
        prof_num = [c for c, k in kinds.items() if k in ("numeric", "numeric_str")]
        prof_cat = [c for c, k in kinds.items() if k == "categorical"]
        missing_cols = [c for c in prof_num + prof_cat if c not in df.columns]
        step_log.append({"step": "verify_fields", "status": "ok",
                         "detail": "表 %s 字段核对：数值 %d 列，分类 %d 列%s" %
                         (tname, len(prof_num), len(prof_cat),
                          ("；缺失列：%s" % missing_cols) if missing_cols else "")})

    # 步骤 3 清洗
    tspec0 = (aspec.get("tables") or [{}])[0]
    for tname, df in list(tables.items()):
        kinds = profile_by_name.get(tname, {})
        prof_num = [c for c, k in kinds.items() if k in ("numeric", "numeric_str")]
        prof_cat = [c for c, k in kinds.items() if k == "categorical"]
        ts = dict(tspec0)
        ts["numeric_columns"] = ts.get("numeric_columns") or prof_num or \
            [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
        ts["categorical_columns"] = ts.get("categorical_columns") or prof_cat
        df2, notes = clean_for_stats(df, ts)
        tables[tname] = df2
        notes_all += ["[%s] %s" % (tname, n) for n in notes]
        step_log.append({"step": "clean", "status": "ok",
                         "detail": "表 %s 清洗：%s" % (tname, "；".join(notes) or "无改动")})

    # 步骤 4 统计
    for tname, df in tables.items():
        kinds = profile_by_name.get(tname, {})
        prof_num = [c for c, k in kinds.items() if k in ("numeric", "numeric_str")]
        prof_cat = [c for c, k in kinds.items() if k == "categorical"]
        num_cols = (aspec.get("numeric_columns") or prof_num or
                    [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])])
        cat_cols = aspec.get("categorical_columns") or prof_cat
        desc_all[tname] = descriptive(df, num_cols, cat_cols)
        for gc in aspec.get("group_comparisons", []):
            if gc.get("table") and gc.get("table") != tname:
                continue
            if gc.get("numeric") in df.columns and gc.get("group") in df.columns:
                res, err = run_group_comparison(df, gc["numeric"], gc["group"],
                                                gc.get("pairs"), gc.get("effect", "cohens_d"),
                                                gc.get("correction", "none"))
                if err:
                    step_log.append({"step": "statistics", "status": "partial",
                                     "detail": "[%s] %s" % (tname, err)})
                else:
                    for r in res:
                        r["table"] = tname
                    comps_all += res
        for cr in aspec.get("correlations", []):
            if cr.get("table") and cr.get("table") != tname:
                continue
            vars_ = [v for v in (cr.get("variables") or []) if v in df.columns]
            rows = run_correlation(df, vars_, cr.get("method", "pearson"), cr.get("correction", "none"))
            for r in rows:
                r["table"] = tname
            corr_all += rows
        step_log.append({"step": "statistics", "status": "ok",
                         "detail": "表 %s 描述统计完成（%d 数值列）" % (tname, len(num_cols))})

    # 步骤 5 出图
    fig_specs = aspec.get("figures") or []
    for i, fs in enumerate(fig_specs):
        tname = fs.get("table")
        if tname not in tables:
            fig_summary = {"file": None, "chart_type": fs.get("chart_type"), "status": "error",
                           "error": "表 %s 未读取到" % tname}
            step_log.append({"step": "figure", "status": "error", "detail": str(fig_summary)})
            figures.append(fig_summary)
            continue
        df = tables[tname]
        try:
            if fs.get("chart_type") == "scatter":
                fig, meth = _make_scatter(df, fs["x"], fs["y"], tname, fs.get("color"))
            else:
                fig, meth = _make_box(df, fs.get("y"), fs.get("x"), tname)
        except Exception as e:
            fig_summary = {"file": None, "chart_type": fs.get("chart_type"), "status": "error",
                           "error": str(e)}
            step_log.append({"step": "figure", "status": "error", "detail": str(fig_summary)})
            figures.append(fig_summary)
            continue
        stem = "dpipe_%02d_%s" % (i, _slug(fs.get("title") or fs.get("chart_type")))
        try:
            fig.savefig(os.path.join(out, stem + ".svg"), format="svg", bbox_inches="tight")
            fig.savefig(os.path.join(out, stem + ".png"), format="png", dpi=120, bbox_inches="tight")
        except Exception as e:
            plt.close(fig)
            fig_summary = {"file": None, "chart_type": fs.get("chart_type"), "status": "error",
                           "error": "导出失败：%s" % e}
            step_log.append({"step": "figure", "status": "error", "detail": str(fig_summary)})
            figures.append(fig_summary)
            continue
        plt.close(fig)
        fig_summary = {"file": stem + ".svg", "chart_type": fs.get("chart_type"),
                       "methodology": meth, "status": "ok", "table": tname}
        figures.append(fig_summary)
        step_log.append({"step": "figure", "status": "ok",
                         "detail": "%s (%s) → %s" % (fs.get("title") or fs.get("chart_type"),
                                                     tname, stem + ".svg")})

    # 步骤 6 写报告
    md = _render_final_md(analysis.get("summary", ""), step_log, desc_all, comps_all,
                          corr_all, notes_all, [f for f in figures if f.get("file")])
    data_io.write_text(os.path.join(out, "final_report.md"), md)
    step_log.append({"step": "report", "status": "ok", "detail": "final_report.md 写入 %d 字节" % len(md)})

    analysis_summary = ("数据表 %d 张；完成导入/字段核对/清洗/描述统计/出图/报告六步。" %
                        len(tables))
    if comps_all:
        analysis_summary += " 组间比较 %d 项。" % len(comps_all)
    if corr_all:
        analysis_summary += " 相关性 %d 对。" % len(corr_all)

    rich = {
        "final_report": md,
        "step_log": step_log,
        "analysis_summary": analysis_summary,
    }
    result = {"status": "ok" if tables and step_log else "partial",
              "summary": analysis.get("summary", ""),
              "sources": [{"type": m.get("kind") or "table", "name": m.get("name"),
                           "file": m.get("rel"), "path": m.get("csv")} for m in manifest],
              "uncertainty": list(analysis.get("uncertainty") or []),
              "gaps": gaps,
              "artifacts": ["final_report.md"] + [f["file"] for f in figures if f.get("file")]}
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
                      "artifacts": result["artifacts"]}, ensure_ascii=False, default=str))
    return 0


# ---------------------------------------------------------------------------
# selftest（demo 材料）
# ---------------------------------------------------------------------------
def _demo_analyze(extracted):
    gcs, cors, figs = [], [], []
    for t in extracted.get("tables", []):
        tname = t.get("name")
        num, cat = [], []
        for c in t.get("columns", []):
            k = c.get("kind")
            if k in ("numeric", "numeric_str"):
                num.append(c["name"])
            elif k == "categorical":
                cat.append(c["name"])
        if num and cat:
            gcs.append({"table": tname, "numeric": num[0], "group": cat[0],
                        "effect": "cohens_d", "correction": "bonferroni"})
            figs.append({"table": tname, "chart_type": "box", "x": cat[0], "y": num[0],
                         "title": "%s by %s" % (num[0], cat[0])})
        if len(num) >= 2:
            cors.append({"table": tname, "method": "pearson",
                         "variables": num[:4], "correction": "fdr_bh"})
            figs.append({"table": tname, "chart_type": "scatter", "x": num[0], "y": num[1],
                         "color": cat[0] if cat else None,
                         "title": "%s vs %s" % (num[1], num[0])})
    return {
        "case_id": extracted.get("case_id"),
        "task_type": "pipeline",
        "summary": "离线自检生成的示例多步分析方案（仅验证链，不冒充正式结果）。",
        "analysis": {
            "tables": [{"drop_duplicates": True, "outliers": "keep",
                        "sentinel_values": _DEFAULT_SENTINELS}],
            "group_comparisons": gcs,
            "correlations": cors,
            "figures": figs,
        },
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
    demo_mat = os.path.join(demo, "materials")
    checks = []
    try:
        ns = argparse.Namespace(case=case_file, input_dir=demo_mat, work=demo_work,
                                material_dir=demo_mat, skill_dir=skill)
        rc = cmd_scan(ns)
        checks.append(("scan", rc == 0))
        ext = data_io.read_json(os.path.join(demo_work, "extracted.json"), {})
        fields = ext.get("contract_fields", [])
        analysis = _demo_analyze(ext)
        ajson = os.path.join(demo_work, "analysis.json")
        data_io.write_json(ajson, analysis)
        nv = argparse.Namespace(input=ajson, work=demo_work, skill_dir=skill)
        rc = cmd_verify(nv)
        checks.append(("verify", rc == 0))
        ne = argparse.Namespace(input=ajson, work=demo_work, output=demo_out, skill_dir=skill)
        rc = cmd_export(ne)
        checks.append(("export", rc == 0))
        result = data_io.read_json(os.path.join(demo_out, "result.json"), {})
        miss = cu.missing_fields(result, fields)
        checks.append(("contract_coverage", len(miss) == 0))
        checks.append(("status_valid", result.get("status") in ("ok", "partial")))
    except Exception as e:
        checks.append(("exception", False))
        print("EXCEPTION:", repr(e))
    for name, ok in checks:
        print(("PASS" if ok else "FAIL"), "-", name)
    return 0 if all(ok for _, ok in checks) else 1


def build_parser():
    p = argparse.ArgumentParser(description="dpipe — 多步数据分析 Agent Skill")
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