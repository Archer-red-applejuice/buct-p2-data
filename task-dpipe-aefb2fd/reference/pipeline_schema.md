# 多步分析编排 result 结构与字段口径

`/app/output/result.json` 顶层字段（对应 `case.json` 的 `output_contract`）。

## 契约字段（必须覆盖）

| 字段 | 类型 | 口径 |
|-|-|-|
| `final_report` | string | 整合报告 markdown：执行步骤、数据处置、描述统计、组间比较、相关性、图件、口径与限制 |
| `step_log` | list | 六段步骤记录，每条 `{step,status,detail[,source]}`；step ∈ import/verify_fields/clean/statistics/figure/report |
| `analysis_summary` | string | 一段话：表数、比较项数、相关对数、图件数、降级点 |

## 通用字段

| 字段 | 口径 |
|-|-|
| `case_id` | 从 `/input/case.json` 复制 |
| `status` | `ok`/`partial`/`blocked` |
| `summary` | 六步概况与主结果 |
| `sources` | 数据来源 `{type,name,file,path}` |
| `uncertainty` | 不确定点 |
| `gaps` | 未覆盖字段/材料缺失 |
| `artifacts` | final_report.md + dpipe_*.svg + dpipe_*.png |

## 六段编排口径

1. **import**：逐表读入，`detail` 记行 × 列；失败记 error 并继续。
2. **verify_fields**：按探查结果核对数值/分类列，缺列显式记录。
3. **clean**：去重（保留首条）、哨兵值→缺失（标注不填补）、异常处置（keep/winsorize/remove），`detail` 写逐项改动。
4. **statistics**：描述统计 + 组间比较 + 相关性，口径与 `data-statistics` skill 一致（五件套齐全）。
5. **figure**：按结构选型（scatter/box），导出 SVG+PNG。
6. **report**：整合 report 写入 `final_report.md`，`detail` 记字节数。

## 一致性

- `step_log` 覆盖六步，`final_report.md` 与 `result.json` 数字一致。
- 任一步失败显式降级（status=error/partial），不静默吞掉。