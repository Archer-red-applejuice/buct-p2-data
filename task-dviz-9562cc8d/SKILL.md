---
name: data-visualization
description: '数据可视化：按连续/分类/关系数据结构选择匹配图表类型，正确编码与图注，导出 SVG 与 PNG，图表方法论可溯源到数据列类型。'
version: 1.0.0
tags:
  - bohrium
  - data
  - visualization
  - matplotlib
---

# 数据可视化（图表类型匹配数据结构）

## 工作目录约定（脚本调用必须带 `$SKILL_DIR` 前缀）

- `$SKILL_DIR` 指向本 skill 根目录（即提交的 `submission/` 目录）。
- 主脚本 `$SKILL_DIR/scripts/viz.py`；结构模板 `$SKILL_DIR/templates/result.template.json`。
- 运行期：`--case` 默认 `/input/case.json`；`--work` 默认 `$WORK_DIR` 退 `/app/work`；`--output` 默认 `$OUT_DIR` 退 `/app/output`。本机无 `python3` 用 `python`。
- 一律写 `python3 "$SKILL_DIR/scripts/viz.py" <子命令> ...`，禁止裸 `scripts/viz.py`。

## 硬规则（违反任何一条都算失败）

1. **先读实际数据，后作图。** 图的数据来自材料实际读到的内容，不以文件名/标签/常识补造数据点。
2. **图表类型匹配数据结构。** 连续×连续用散点/线，分类×连续用箱线/柱状，分布用直方图，关系（相关矩阵）用热图；不得用饼图冒充严谨图表。
3. **正确编码与图注。** 坐标轴、图例、单位、样本量、来源写入图内或 methodology；分类排序/颜色映射有明确规则。
4. **SVG 与 PNG 双导出。** 每张图落 `fig_*.svg`（矢量）+ `fig_*.png`（栅格预览），二者内容一致。
5. **契约字段一个不能少。** `result.json` 覆盖 `output_contract` 全部字段（`setdefault` 补全），材料不支持写「未报告（材料未提供 X）」+ `gaps`。
6. **状态诚实。** 某图因数据结构不匹配无法绘制时，在 `charts` 里如实写 error 而非假图；`status` 按实际情况。
7. **脚本空产出兜底。** 数据读不到/解析失败也产出结构完整、`status=partial` 的 `result.json`。
8. **预算红线。** S0 `scan` 与 S5 `verify/export` 零模型请求；SVG/PNG 由脚本确定性生成。

## 1. 适用场景

把固定真实数据（连续/分类/关系结构）转成与结构匹配、可复用、可复核的图件。三不变式：图型匹配数据、图注完整可读、SVG 可再编辑（不以位图冒充矢量）。

## 2. 输入契约

先读 `/input/case.json` 确认 `case_id` 与 `output_contract`。输入数据逐表遍历（csv/sqlite/xlsx），脚本按列类型判定：连续列（≥80% 可解析数值）、分类列（低基数）、文本列。Agent 在 `analysis.json` 里给每张图指定 `chart_type/x/y/color`（也可留空用缺省生成）。

## 3. 工作流

**S0 抽取（零模型请求）**
`python3 "$SKILL_DIR/scripts/viz.py" scan --case /input/case.json --input /input --work /app/work`
探查 schema/列类型 → `/app/work/extracted.json`，原始表落 `/app/work/tables/*.csv`，写 `case_id.txt`/`contract.json`。

**S1–S4 设计图（模型）**：按数据结构选定图表类型与变量映射，写 `/app/work/analysis.json`（§4）。

**S5 校验导出（零模型请求）**
`python3 "$SKILL_DIR/scripts/viz.py" verify --input /app/work/analysis.json --work /app/work`
`python3 "$SKILL_DIR/scripts/viz.py" export --input /app/work/analysis.json --work /app/work --output /app/output`
写 `result.json` + `fig_*.svg` + `fig_*.png`。

## 4. 结构数据（analysis.json 顶层）

```json
{
  "case_id": "...",
  "task_type": "visualization",
  "summary": "...",
  "analysis": {
    "figures": [
      {"table":"iris_sample","chart_type":"scatter","x":"sepal_length","y":"sepal_width","color":"species","title":"Sepal width vs length"}
    ]
  },
  "contract": {"charts":"", "figure_files":"", "chart_methodology":""},
  "sources": [], "uncertainty": [], "gaps": []
}
```

支持图表类型：`scatter`（连续×连续，含线性拟合 R²）、`histogram`（单列分布）、`box`（分类×连续）、`bar`（分类聚合）、`line`（时间/有序序列）、`heatmap`（连续×连续相关矩阵）。

## 5. 输出契约

`result.json` 顶层 = `case_id` + `output_contract` 全部字段 + `status` + `summary` + `sources` + `uncertainty` + `gaps` + `charts` + `figure_files` + `chart_methodology`。字段口径见 `reference/visualization_schema.md`。

## 6. 预算与降级

默认 64 请求/900s/16k token。先落 analysis.json 骨架；时间不足优先保 2–4 张核心图（连续×分类的箱线 + 连续×连续的散点）。S0/S5 与绘图零模型请求。

## 7. 异常与降级

| 情况 | 处置 |
|-|-|
| 某列类型无法判定 | 写 gap，按文本列处理并注明 |
| 变量缺失/类型不匹配 | 该图 status=error 并在 charts 说明，不造假图 |
| 字体渲染失败 | 回退 DejaVu Sans，不因中文字体缺而失败 |
| 数据读取失败 | status=partial，字段补「未报告（材料未提供 X）」 |
| 无法满足 output_contract | status=blocked，字段仍 setdefault 补全 |

## 8. 质量自检（对照评分）

- 实际效果 40：图型匹配、编码/图注正确、SVG+PNG 齐全、图与数据一致。
- 使用增益 25：scan/verify/export 与绘图零模型请求；SVG 源文件直接复用。
- 创新增益 15：按列类型自动匹配图型 + methodology 溯源。
- 可靠体验 10：换数据/重复运行稳定；缺列降级不崩。
- 生态贡献 10：SKILL.md + 脚本 + templates + reference + demo + SELF_EVAL。

## 9. 失败模式

- 饼图/3D 图滥用、图型与结构不匹配 → 实际效果失分。
- 无单位/无图例/无样本量、颜色无映射 → 编码图注失分。
- 只出 PNG 无 SVG → 可编辑产物失分。
- 图数据与源表不一致 → 复核失败。

## 10. 溯源与一致性自检

- `scan` 每表带列类型判定（continuous/categorical/missing），是图表选型的依据。
- `verify` 校验 contract 覆盖与 analysis 结构；exit 0=过 / 1=FAIL。
- `export` 的 `charts[]` 每张带 x/y/x_type/y_type/rationale，图件文件名稳定可复现。
- `selftest`（`python3 "$SKILL_DIR/scripts/viz.py" selftest`）用 demo 案例跑 scan→export 全链，产出真实 SVG+PNG；改完脚本先跑它。