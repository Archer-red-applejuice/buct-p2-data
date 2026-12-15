# demo（自建示例，非竞赛数据）

自建 UCI 风格样例，用于验证六段流水线。

- `concrete_sample.csv` / `iris_sample.csv` / `wine_sample.csv`：iris 含分类 `species` 用于组间比较与箱线图。
- `case.json`：示例 output_contract（final_report / step_log / analysis_summary）。

运行 `python3 "$SKILL_DIR/scripts/dpipe.py" selftest` 跑通六段全链并产出 final_report.md + 图；`work/` 与 `output/` 由 selftest 生成。