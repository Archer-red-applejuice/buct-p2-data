---
name: multi-step-analysis-agent
description: '多步数据分析编排：导入、核对字段、清洗、统计、出图、写报告六段流水线，每步留痕，输出整合报告与图件。'
version: 1.0.0
tags:
  - bohrium
  - data
  - pipeline
  - reporting
---

# 多步数据分析编排（每步留痕）

## 工作目录约定（脚本调用必须带 `$SKILL_DIR` 前缀）

- `$SKILL_DIR` 指向本 skill 根目录（即提交的 `submission/` 目录）。
- 主脚本 `$SKILL_DIR/scripts/dpipe.py`；结构模板 `$SKILL_DIR/templates/result.template.json`。
- 运行期：`--case` 默认 `/input/case.json`；`--work` 默认 `$WORK_DIR` 退 `/app/work`；`--output` 默认 `$OUT_DIR` 退 `/app/output`。本机无 `python3` 用 `python`。
- 一律写 `python3 "$SKILL_DIR/scripts/dpipe.py" <子命令> ...`，禁止裸 `scripts/dpipe.py`。

## 硬规则（违反任何一条都算失败）

1. **先读实际数据，后分析。** 所有结论来自材料实际读到的内容，不以文件名/标签/常识补造。
2. **六段编排不跳步。** 导入 → 核对字段 → 清洗 → 统计 → 出图 → 写报告，每步在 `step_log` 留下 `step/status/detail` 记录；任一步失败要显式降级，不静默吞掉。
3. **统计口径与 dstat 一致。** 检验方法+样本量+统计量+p 值+效应量齐备，缺失/异常/重复处置透明。
4. **图表类型匹配数据结构。** 连续/分类正确映射；SVG+PNG 双导出。
5. **契约字段一个不能少。** `result.json` 覆盖 `output_contract` 全部字段（`setdefault` 补全），材料不支持写「未报告（材料未提供 X）」+ `gaps`。
6. **状态诚实。** 每步状态、不确定性、缺口如实；整体不完整就 `partial`。
7. **脚本空产出兜底。** 数据读不到/解析失败也产出结构完整、`status=partial` 的 `result.json`。
8. **预算红线。** S0 `scan` 与 S5 `verify/export` 零模型请求。

## 1. 适用场景

把一份原始数据走完「导入→核对字段→清洗→统计→出图→写报告」全流程，输出一份整合报告（Markdown）+ 图件 + 全程 step_log，使每一步都可复盘、可重放。适合需要端到端、可追溯的固定真实数据分析任务。

## 2. 输入契约

先读 `/input/case.json` 确认 `case_id` 与 `output_contract`。输入数据逐表遍历（csv/sqlite/xlsx）。Agent 在 `analysis.json` 中给关键决策（清洗口径、比较/相关变量、出图映射）定策略；脚本据此确定性执行六步。

## 3. 工作流

**S0 抽取（零模型请求）**
`python3 "$SKILL_DIR/scripts/dpipe.py" scan --case /input/case.json --input /input --work /app/work`
探查 schema/类型/缺失/异常/重复 → `/app/work/extracted.json`，原始表落 `/app/work/tables/*.csv`。

**S1–S4 定策略并落 analysis.json（模型）**：核对字段、定清洗与统计、选出图映射，写 `/app/work/analysis.json`（§4）。

**S5 校验导出（零模型请求）**
`python3 "$SKILL_DIR/scripts/dpipe.py" verify --input /app/work/analysis.json --work /app/work`
`python3 "$SKILL_DIR/scripts/dpipe.py" export --input /app/work/analysis.json --work /app/work --output /app/output`
写 `result.json` + `final_report.md` + `dpipe_*.svg` + `dpipe_*.png`，`step_log` 覆盖六步。

## 4. 结构数据（analysis.json 顶层）

```json
{
  "case_id": "...",
  "task_type": "pipeline",
  "summary": "...",
  "analysis": {
    "tables": [{"drop_duplicates": true, "outliers": "keep|winsorize|remove", "sentinel_values": []}],
    "numeric_columns": [], "categorical_columns": [],
    "group_comparisons": [{"table":"iris_sample","numeric":"sepal_length","group":"species","effect":"cohens_d","correction":"bonferroni"}],
    "correlations": [{"table":"concrete_sample","method":"pearson","variables":["cement","strength"],"correction":"fdr_bh"}],
    "figures": [{"table":"iris_sample","chart_type":"scatter","x":"sepal_length","y":"sepal_width","color":"species","title":"..."}]
  },
  "contract": {"final_report":"", "step_log":"", "analysis_summary":""},
  "sources": [], "uncertainty": [], "gaps": []
}
```

## 5. 输出契约

`result.json` 顶层 = `case_id` + `output_contract` 全部字段 + `status` + `summary` + `sources` + `uncertainty` + `gaps` + `final_report` + `step_log` + `analysis_summary` + `artifacts`。字段口径见 `reference/pipeline_schema.md`。

## 6. 预算与降级

默认 64 请求/900s/16k token。先落 analysis.json 骨架；时间不足优先保导入/核对/清洗/报告四步，统计与图可降级但必须留痕「未完成原因」。S0/S5 零模型请求。

## 7. 异常与降级

| 情况 | 处置 |
|-|-|
| 某表读取失败 | step_log 记 error，继续处理其余表；整体不判 ok |
| 字段核对发现缺列 | step_log 记 verify_fields 详情，统计跳过缺列 |
| 统计样本不足 | 该组比较记 gap，不编造 p 值 |
| 图无法绘制 | charts 记 error，report 不引用假图 |
| 数据读取失败 | status=partial，字段补「未报告（材料未提供 X）」 |

## 8. 质量自检（对照评分）

- 实际效果 40：六步齐全且每步留痕，报告与 step_log/数据一致，统计口径正确。
- 使用增益 25：scan/verify/export 与统计绘图零模型请求；final_report.md + 图直接复用。
- 创新增益 15：可重放的编排（每步可复盘），而非一次性脚本。
- 可靠体验 10：换数据/重复运行稳定；失败降级可追溯。
- 生态贡献 10：SKILL.md + 脚本 + templates + reference + demo + SELF_EVAL。

## 9. 失败模式

- 跳步/静默吞错误 → 每步留痕失分。
- 统计缺效应量、缺失当 0 → 统计严谨性失分。
- 图型不匹配、只出位图 → 图件失分。
- 报告与 step_log/result.json 数字不一致 → 可复核失分。

## 10. 溯源与一致性自检

- `scan` 每表带列类型/缺失/异常探查（`source`）。
- `verify` 校验 contract 覆盖与 analysis 结构；exit 0=过 / 1=FAIL。
- `export` 的 `step_log` 覆盖六步（import/verify_fields/clean/statistics/figure/report），每条带 status+detail；`final_report.md` 与 `result.json` 数字一致。
- `selftest`（`python3 "$SKILL_DIR/scripts/dpipe.py" selftest`）用 demo 案例跑 scan→export 全链；改完脚本先跑它。