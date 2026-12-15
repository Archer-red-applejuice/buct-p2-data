# data-visualization — 数据可视化 Skill

按连续/分类/关系数据结构选择匹配图表类型，正确编码与图注，导出 SVG（矢量源）+ PNG（预览）。

## 使用

```bash
python3 "$SKILL_DIR/scripts/viz.py" scan    --case /input/case.json --input /input --work /app/work
python3 "$SKILL_DIR/scripts/viz.py" verify  --input /app/work/analysis.json --work /app/work
python3 "$SKILL_DIR/scripts/viz.py" export  --input /app/work/analysis.json --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/viz.py" selftest
```

## 方法

1. `scan` 按列类型判定 continuous/categorical/missing，原始表落 `work/tables/*.csv`。
2. Agent 在 `analysis.json` 指定每张图的 `chart_type/x/y/color`。
3. `export` 确定性绘图：scatter（连续×连续 + 线性拟合 R²）/ histogram / box（分类×连续）/ bar / line / heatmap；每张导出 SVG+PNG，`charts[]` 带 x_type/y_type/rationale 溯源。

## 限制

- 中文字体缺时回退 DejaVu Sans；无单位不杜撰单位。
- 某图数据结构不匹配时 status=error 并说明，不造假图。

## 失败处理

数据缺失/读不到时 `result.json` 结构完整、`status=partial`，契约字段补「未报告」+ gaps。

## 自查

- `selftest`：用 demo 二表（concrete/iris）跑通全链，产真实 SVG+PNG；已通过。
- `check_package.py submission`：全 PASS（PNG 仅 demo 运行时产物，提交前清理）。
- frontmatter yaml 校验：通过。