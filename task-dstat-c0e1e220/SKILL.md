---
name: statistical-analysis
description: '统计分析：正确处置缺失/异常/重复后做描述统计与组间比较/相关性检验，写明检验方法、样本量、统计量、p 值与效应量，产出可复核的统计报告。'
version: 1.0.0
tags:
  - bohrium
  - data
  - statistics
  - hypothesis-testing
---

# 统计分析（检验方法与效应量齐备）

## 工作目录约定（脚本调用必须带 `$SKILL_DIR` 前缀）

- `$SKILL_DIR` 指向本 skill 根目录（即提交的 `submission/` 目录）。
- 主脚本 `$SKILL_DIR/scripts/dstat.py`；结构模板 `$SKILL_DIR/templates/result.template.json`。
- 运行期：`--case` 默认 `/input/case.json`；`--work` 默认 `$WORK_DIR` 退 `/app/work`；`--output` 默认 `$OUT_DIR` 退 `/app/output`。本机无 `python3` 用 `python`。
- 一律写 `python3 "$SKILL_DIR/scripts/dstat.py" <子命令> ...`，禁止裸 `scripts/dstat.py`。

## 硬规则（违反任何一条都算失败）

1. **先读实际数据，后统计。** 所有统计来自材料实际读到的内容（CSV/SQLite/xlsx），不以文件名/标签/常识补造样本、变量或结论。
2. **正确处置缺失/异常/重复。** 先侦查后处置：缺失不按 0 统计、异常（如 IQR 极值）显式说明处置方式、重复显式去重并留痕；处置动作写入统计方法说明。
3. **检验方法+样本量+统计量+p 值+效应量五件套齐全。** 组间比较写明正态性/方差齐性假设检验结论、所用检验、各组样本量、统计量、p 值与效应量；相关分析写明方法、样本量、r、p（必要时置信区间与多重校正）。
4. **不编造统计结论。** 样本不足/无法检验时写「样本不足/未报告」，不凑 p 值与效应量。
5. **契约字段一个不能少。** `result.json` 覆盖 `output_contract` 全部字段（`setdefault` 补全），材料不支持写「未报告（材料未提供 X）」+ `gaps`。
6. **状态诚实。** `status/sources/uncertainty/gaps` 如实标注；产出不完整就 `partial`。
7. **脚本空产出兜底。** 数据读不到/解析失败也产出结构完整、`status=partial` 的 `result.json`。
8. **预算红线。** S0 `scan` 与 S5 `verify/export` 零模型请求。

## 1. 适用场景

对固定真实数据（如 UCI Concrete/Iris/Wine 或汇总表）做描述统计、组间比较与相关性，输出一份可复核的统计报告。要素齐备是底线：每项检验都写清**用什么方法、样本多少、统计量是什么、p 多少、效应多大**。

## 2. 输入契约

先读 `/input/case.json` 确认 `case_id` 与 `output_contract`。输入数据逐表遍历（csv/sqlite/xlsx），用脚本判定每列类型（数值/分类/文本）。统计策略由 Agent 在 `analysis.json` 中指定：
- `numeric_columns`/`categorical_columns`（可缺省，脚本按探查结果自动定）。
- `group_comparisons`（数值列 × 分组列，自动选 t/Welch/Mann-Whitney 或 ANOVA/Kruskal + 成对比较）。
- `correlations`（pearson/spearman/kendall 选一）。

## 3. 工作流

**S0 抽取（零模型请求）**
`python3 "$SKILL_DIR/scripts/dstat.py" scan --case /input/case.json --input /input --work /app/work`
探查 schema/缺失/重复/异常 → `/app/work/extracted.json`，原始表落 `/app/work/tables/*.csv`，写 `case_id.txt`/`contract.json`。

**S1–S4 分析与落 analysis.json（模型）**：读 `extracted.json`，做缺失/异常/重复处置，指定比较与相关变量，把策略写成 `/app/work/analysis.json`（§4），并把 `contract` 各字段填实际内容或留空由 export 推导。

**S5 校验导出（零模型请求）**
`python3 "$SKILL_DIR/scripts/dstat.py" verify --input /app/work/analysis.json --work /app/work`
`python3 "$SKILL_DIR/scripts/dstat.py" export --input /app/work/analysis.json --work /app/work --output /app/output`
写 `result.json` + `statistical_report.md`。

## 4. 结构数据（analysis.json 顶层）

```json
{
  "case_id": "...",
  "task_type": "statistics",
  "summary": "...",
  "analysis": {
    "tables": [{"drop_duplicates": true, "outliers": "keep|winsorize|remove", "sentinel_values": []}],
    "numeric_columns": [],
    "categorical_columns": [],
    "group_comparisons": [{"table":"iris_sample","numeric":"sepal_length","group":"species","effect":"cohens_d","correction":"bonferroni"}],
    "correlations": [{"table":"concrete_sample","method":"pearson","variables":["cement","strength"],"correction":"fdr_bh"}]
  },
  "contract": {"summary_statistics":"", "statistical_tests":"", "correlation_analysis":"", "conclusions":""},
  "sources": [], "uncertainty": [], "gaps": []
}
```

效应量口径：参数检验用 Cohen's d（两样本）/η²（ANOVA），非参数用 Cliff's delta（两样本）/ε²（Kruskal）；相关给出 pearson r 的 95% CI。

## 5. 输出契约

`result.json` 顶层 = `case_id` + `output_contract` 全部字段 + `status` + `summary` + `sources` + `uncertainty` + `gaps` + `statistical_report` + `summary_statistics` + `statistical_tests` + `correlation_analysis` + `conclusions`。字段口径见 `reference/statistics_schema.md`。

## 6. 预算与降级

默认 64 请求/900s/16k token；先落 analysis.json 骨架，时间不足优先保描述统计与组间比较，相关性可降级但不可省略样本量与 p 值。S0/S5 零模型请求。

## 7. 异常与降级

| 情况 | 处置 |
|-|-|
| 样本量 <3 | 不输出 p 值/效应量，写「样本不足」，记 gap |
| 分组层数 <2 | 跳过组间比较，记 gap |
| 缺失/异常过多 | 显式写处置方式（剔除/保留），方法说明逐条列出 |
| 数据读取失败 | status=partial，字段补「未报告（材料未提供 X）」 |
| 无法满足 output_contract | status=blocked，字段仍 setdefault 补全 |

## 8. 质量自检（对照评分）

- 实际效果 40：处置透明、五件套齐备（方法/样本量/统计量/p/效应量）、数字与脚本一致。
- 使用增益 25：scan/verify/export 零模型请求；statistical_report.md 直接复用。
- 创新增益 15：自动选检验 + 效应量 + 多重校正，而非套模板。
- 可靠体验 10：换数据/重复运行稳定；离线自检覆盖。
- 生态贡献 10：SKILL.md + 脚本 + templates + reference + demo + SELF_EVAL。

## 9. 失败模式

- 只给均值不写检验/样本量/p → 实际效果失分。
- 缺失当 0、异常/重复不说明 → 红线。
- 效应量缺失或算错口径 → 统计严谨性失分。
- 结论编造、p 值虚报 → 直接失败。

## 10. 溯源与一致性自检

- `scan` 每表带缺失/重复/异常/类型探查（`source`）。
- `verify` 校验 contract 覆盖与 analysis 结构；exit 0=过 / 1=FAIL。
- `export` 生成 `statistical_report.md` 与 `result.json`，数字与报告一一对应。
- `selftest`（`python3 "$SKILL_DIR/scripts/dstat.py" selftest`）用 demo 案例跑 scan→export 全链；改完脚本先跑它。