# demo（自建示例，非竞赛数据）

自建 mock 案例：城市空气质量季度汇总表，注入 4 类故障用于验证清洗链。

- `materials/air_quality_quarterly.csv`：含 latin-1 误读乱码（`SÃ£o Paulo`）、`未检测`/`N.D.`/空哨兵值、1 行重复、pm10 单位故障值 21400。
- `materials/dictionary.md` / `qc_rules.md` / `workorder.md`：数据字典、逐指标 QC 规则、清洗工单（均标注「示例」）。
- `case.json`：示例 output_contract（cleaned_table / cleaning_rules / data_quality_report / change_log）。

运行 `python3 "$SKILL_DIR/scripts/dclean.py" selftest` 会用本案例跑通 scan→export 全链并断言契约全覆盖；`work/` 与 `output/` 由 selftest 生成。