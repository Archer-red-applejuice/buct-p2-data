# demo（自建示例，非竞赛数据）

自建 UCI 风格样例（确定性种子生成），注入重复/缺失/异常用于验证统计链。

- `concrete_sample.csv` / `iris_sample.csv` / `wine_sample.csv`：各含 1 行重复、若干缺失、个别 IQR 极值；iris 含分类列 `species`（3 组）用于组间比较。
- `case.json`：示例 output_contract（summary_statistics / statistical_tests / correlation_analysis / conclusions）。

运行 `python3 "$SKILL_DIR/scripts/dstat.py" selftest` 跑通 scan→export 全链；`work/` 与 `output/` 由 selftest 生成。