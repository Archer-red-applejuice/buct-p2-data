# 数据可视化 result 结构与字段口径

`/app/output/result.json` 顶层字段（对应 `case.json` 的 `output_contract`）。

## 契约字段（必须覆盖）

| 字段 | 类型 | 口径 |
|-|-|-|
| `charts` | list | 每张图：`status`(ok/error)、`title`、`chart_type`、`x`/`y`/`color` 映射、`x_type`/`y_type`（continuous/categorical）、`source`、`svg`/`png` 文件名、`error`（失败原因） |
| `figure_files` | list | 导出文件清单 `{file,format}`，SVG 与 PNG 各一份 |
| `chart_methodology` | string | 每张图的选型依据（数据结构→图表类型）、编码/图注/单位/样本量、数据来源 |

## 通用字段

| 字段 | 口径 |
|-|-|
| `case_id` | 从 `/input/case.json` 复制 |
| `status` | `ok`/`partial`/`blocked` |
| `summary` | 图表范围、结构匹配、导出情况 |
| `sources` | 数据来源 `{type,name,file,path}` |
| `uncertainty` | 不确定点 |
| `gaps` | 未覆盖字段/材料缺失 |
| `artifacts` | 图件文件名 |

## 图表类型 ↔ 数据结构

| 结构 | 图表类型 | 说明 |
|-|-|-|
| 连续 × 连续 | scatter | 含线性拟合与 R² |
| 单列连续 | histogram | 分布 |
| 分类 × 连续 | box | 箱线 + 离群点 |
| 分类聚合 | bar | 计数/均值 |
| 有序/时间序列 | line | 趋势 |
| 连续 × 连续（多变量） | heatmap | 相关矩阵 |

## 编码与图注口径

- 坐标轴写变量名 + 单位（从字典获得，无单位则不写）。
- 分类用图例或刻度标签，颜色映射到具体分组。
- 图中标注样本量（如 `n=24`）与数据来源。
- 中文字体缺时回退 DejaVu Sans，不因此失败。