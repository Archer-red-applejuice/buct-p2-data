# demo（自建示例，非竞赛数据）

自建 UCI 风格样例，用于验证图表链。

- `concrete_sample.csv`（连续多列）、`iris_sample.csv`（连续 4 列 + 分类 `species`）。
- `case.json`：示例 output_contract（charts / figure_files / chart_methodology）。

运行 `python3 "$SKILL_DIR/scripts/viz.py" selftest` 跑通 scan→export 全链并产出真实 SVG+PNG；`work/` 与 `output/` 由 selftest 生成。