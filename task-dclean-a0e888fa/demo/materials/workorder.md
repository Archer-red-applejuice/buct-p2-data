# 城市空气质量季度汇总表 · 清洗工单（示例）

> 自建 mock 材料，仅用于 selftest 演示。

1. 读入 `air_quality_quarterly.csv`（保留原始文本，不猜测类型）。
2. 对照 `dictionary.md` 逐字段核对语义与单位。
3. 套用 `qc_rules.md` 逐字段清洗：编码修复 → trim → 数值化 → QC 范围。
4. 哨兵值 `未检测` / `N.D.` / 空 → 标注缺失，不填补。
5. 按 `city + quarter` 去重，记录被删重复条数及理由。
6. 对超出 QC 范围的异常值：标注（或按规则剔除）并记录行定位。
7. 产出：清洗后表 `cleaned_*.csv` + `cleaning_log.jsonl` + `data_quality_report.md` + `cleaning_rules.md`。