# 数据清洗 result 结构与字段口径

`/app/output/result.json` 顶层字段（对应 `case.json` 的 `output_contract`，其余为通用契约字段）。

## 契约字段（必须覆盖）

| 字段 | 类型 | 口径 |
|-|-|-|
| `cleaned_table` | object | 清洗后表的元信息：`columns`（列名）、`n_rows`（去重后行数）、`path`（cleaned_000.csv）、`note`（行数口径说明） |
| `cleaning_rules` | list | 逐字段清洗规则：`rule_id/field/action/condition/source`。每条动作有规则来源 |
| `data_quality_report` | string | 质量报告 markdown：缺失/重复/异常/编码故障/遗留问题逐表列出，含行数变化 |
| `change_log` | list | 逐条改动：`rule_id/field/action/before/after/count/source`，可溯源到规则与文件行 |

## 通用字段

| 字段 | 口径 |
|-|-|
| `case_id` | 从 `/input/case.json` 复制 |
| `status` | `ok`（全部完成）/`partial`（部分完成或降级）/`blocked`（无法满足契约） |
| `summary` | 数据范围、主要故障类型、清洗动作、遗留问题 |
| `sources` | 数据与文档来源列表 `{type,name,file,path}` |
| `uncertainty` | 无法确定/待人工确认的点 |
| `gaps` | 未覆盖的契约字段或材料缺失项 `{field,reason}` |
| `artifacts` | 产物文件名（cleaned_000.csv / cleaning_log.jsonl / cleaning_rules.md / data_quality_report.md） |

## 关键口径

- **缺失处理**：只「标注」不填补。空串、`NA`、`未检测`、`N.D.`、`-` 等哨兵值在清洗表保留为缺失值，log 记 `missing_annotate`，不写 0、不插补。
- **去重**：整行重复保留首条，`change_log` 记 `dedup` 及删除行数，不隐瞒。
- **编码修复**：只做确定性回解（UTF-8 被 latin-1 误读的 `Ã©` 类），无法确定的原样保留并记 gap。
- **单位换算**：只在规则给定换算因子时进行，`change_log` 记 `unit_convert` 与因子。
- **不推断总体统计**：本 skill 不做任何推断统计，只做清洗与质量描述。