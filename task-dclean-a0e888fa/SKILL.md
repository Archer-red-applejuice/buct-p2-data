---
name: data-cleaning
description: '数据清洗：读取 CSV/SQLite/xlsx 实际数据，按数据字典与逐指标 QC 规则做编码修复、去重、单位换算、缺失标注，产出清洗后表与数据质量报告；不填补缺失、不推断总体统计，每条改动可溯源到规则。'
version: 1.0.0
tags:
  - bohrium
  - data
  - cleaning
  - qc
---

# 数据清洗（清洗工单驱动，逐字段可溯源）

## 工作目录约定（脚本调用必须带 `$SKILL_DIR` 前缀）

- `$SKILL_DIR` 指向本 skill 根目录（即提交的 `submission/` 目录）。
- 主脚本 `$SKILL_DIR/scripts/dclean.py`；结构模板 `$SKILL_DIR/templates/result.template.json`。
- 运行期：`--case` 默认指向 `/input/case.json`；`--work` 默认取 `$WORK_DIR` 再退 `/app/work`；`--output` 默认取 `$OUT_DIR` 再退 `/app/output`。本机无 `python3` 用 `python`。
- 一律写 `python3 "$SKILL_DIR/scripts/dclean.py" <子命令> ...`，禁止裸 `scripts/dclean.py` 相对路径。

## 硬规则（违反任何一条都算失败）

1. **先读实际数据，后处理。** 所有数值/字段/结论来自材料实际读到的内容（CSV/SQLite/xlsx），不以文件名、标签、常识暗示补造。
2. **缺失/异常/重复如实报告。** 不把缺失当 0、不隐瞒整行删除、不忽略异常与重复；每条改动记入 `change_log` 并溯源到具体规则（`rule_id` + `file:line`）。
3. **不填补、不推断。** 缺失/非法值只做「标注」（保留原值或标记为缺失），不插补数值、不推断总体统计量、不代答业务结论。
4. **清洗工单与规则对齐。** 逐字段清洗必须挂到材料里的数据字典/QC 规则/清洗工单；抽不到的规则显式写入 `gaps`。
5. **契约字段一个不能少。** `result.json` 覆盖 `output_contract` 全部字段（`setdefault` 补全），材料不支持写「未报告（材料未提供 X）」+ `gaps`，不得整字段省略。
6. **状态诚实。** `status/sources/uncertainty/gaps` 如实标注；产出不完整就 `partial`，不谎报 `ok`。
7. **脚本空产出兜底。** 数据读不到/解析失败也产出结构完整、`status=partial` 的 `result.json`，不 exit 1 只留 error。
8. **预算红线。** S0 `scan` 与 S5 `verify/export` 零模型请求；模型预算只留给逐字段清洗策略。

## 1. 适用场景

把一份或多份「含故障的汇总表/数据集」（编码乱码、缺失、重复、单位不一致、脏值）清洗成可复用的干净表，并产出**逐字段可溯源**的清洗记录与数据质量报告。三不变式：
- **改得对**：清洗动作有规则依据，不凭默认动作删值、填值。
- **查得着**：任意一条改动都能定位到规则与来源文件行。
- **说得清**：遗留的缺失/异常/疑点在质量报告与 gaps 中显式列出。

## 2. 输入契约

先读 `/input/case.json`，确认 `case_id` 与 `output_contract` 字段名。输入材料位于 `/input/`（逐一遍历）：

- 数据表（csv/tsv/sqlite/xlsx/xls，一次或多次导入）。
- 数据字典（字段口径、单位、取值域）。
- 每指标 QC 规则（范围、精度、单位换算、非法值定义）。
- 清洗工单（期望执行的清洗清单，如「修复编码」「去重」「单位换算」「缺失标注」）。

**口径纪律**：读到的 schema/缺失/重复/异常以脚本 `scan` 探查结果为准；字典/规则/工单中无法在材料里找到依据的条目记入 gaps。

## 3. 工作流

**S0 抽取（零模型请求）**
`python3 "$SKILL_DIR/scripts/dclean.py" scan --case /input/case.json --input /input --work /app/work`
探查 schema/缺失/重复/编码故障/异常值 → `/app/work/extracted.json`；原始表按字符串整体落到 `/app/work/tables/*.csv`；写 `case_id.txt` 与 `contract.json`。

**S1–S3 制定清洗策略（模型）**：读 `extracted.json`，对照字典/规则/工单，确定每条动作的 `rule_id`、作用字段、动作（编码修复/去重/单位换算/缺失标注/…）、判定条件。

**S4 落 cleaning.json（模型）**：把逐字段清洗策略写成 `/app/work/cleaning.json`（结构见 §4），`contract` 里填入 `output_contract` 各字段的实际内容（或留空由 export 从确定性结果推导）。

**S5 校验导出（零模型请求）**
`python3 "$SKILL_DIR/scripts/dclean.py" verify --input /app/work/cleaning.json --work /app/work`
再 `python3 "$SKILL_DIR/scripts/dclean.py" export --input /app/work/cleaning.json --work /app/work --output /app/output`
写 `/app/output/result.json` + `cleaned_000.csv` + `cleaning_log.jsonl` + `cleaning_rules.md` + `data_quality_report.md`。

## 4. 结构数据（cleaning.json 顶层）

```json
{
  "case_id": "...",
  "task_type": "cleaning",
  "summary": "<清洗范围与主结论>",
  "cleaning": {
    "drop_duplicates": true,
    "sentinels": ["未检测", "N.D.", "NA", ""],
    "actions": [
      {"rule_id":"enc_repair","field":"city","action":"encoding_repair","condition":"字符串含 U+FFFD/latin-1 乱码","before":"SÃ£o Paulo","after":"São Paulo","source":"dictionary.md:12"}
    ],
    "unit_conversions": [{"field":"pm25","from":"µg/m³","to":"µg/m³ * 1.0","factor":1.0,"rule":"qc_rules.md:5"}],
    "missing_annotations": [{"field":"pm10","sentinel":"未检测","count":2}]
  },
  "contract": {"cleaned_table":"", "cleaning_rules":"", "data_quality_report":"", "change_log":""},
  "sources": [], "uncertainty": [], "gaps": []
}
```

`contract` 各字段可留空，export 会用确定性结果推导；也可以直接填入实际内容绕过推导。

## 5. 输出契约

`/app/output/result.json` 顶层 = `case_id` + `output_contract` 全部字段 + `status` + `summary` + `sources` + `uncertainty` + `gaps` + `artifacts` + `change_log` + `cleaning_rules` + `data_quality_report` + `cleaned_table`。
`status` 优先级 `blocked > partial > ok`。字段口径见 `reference/cleaning_schema.md`。

## 6. 预算与降级

默认 64 请求/900s/16k token。先落 cleaning.json 骨架；时间不足优先保「编码修复 + 去重 + 缺失标注」三类最高频动作，S0/S5 零模型请求。

## 7. 异常与降级

| 情况 | 处置 |
|-|-|
| 材料缺失（无数据/字典/规则/工单） | 相关项记入 gaps(type=material_missing)，不清洗不存在的字段 |
| 数据读取失败 | 产出 status=partial 的 result.json，字段补「未报告（材料未提供 X）」 |
| 规则与数据冲突 | 记入 gaps(type=conflict)，不强行改造数字 |
| 编码故障无法确定原字符 | 记入 gaps(type=uncertain)，原样保留并标注 |
| 无法满足 output_contract | status=blocked 并写原因，字段仍 setdefault 补全 |

## 8. 质量自检（对照评分）

- 实际效果 40：清洗正确（编码修复/去重/单位/标注），每字段动作可溯源到规则，质量报告列出遗留问题。
- 使用增益 25：scan/verify/export 零模型请求；cleaned_000.csv + cleaning_log.jsonl 直接复用。
- 创新增益 15：规则→动作→溯源→质量报告一体化，而非空白模板。
- 可靠体验 10：换数据/多次运行稳定；空数据/失败输入降级为 partial。
- 生态贡献 10：SKILL.md + 脚本 + templates + reference + demo + SELF_EVAL + 失败模式。

## 9. 失败模式

- 不看规则直接删值/填值 → 改得对失分。
- 隐瞒整行删除、把缺失当 0、忽略重复/异常 → 红线。
- 编码只修一半、去重口径不明 → 查得着失分。
- 质量报告无遗留问题说明、gaps 为空却号称全清 → 说得清失分。

## 10. 溯源与一致性自检（脚本可复核）

- `scan` 的 `extracted.json` 每张表带 schema/缺失/重复/异常/编码故障探查结果（`source` + `file` + `line`）。
- `verify` 校验 `output_contract` 覆盖与 cleaning 结构完整性（退出 0=过 / 1=有 FAIL）。
- `export` 生成 `result.json` + 4 个可编辑产物，`cleaning_log.jsonl` 每条含 `rule_id/field/action/before/after/source`。
- `selftest`（`python3 "$SKILL_DIR/scripts/dclean.py" selftest`）用 demo mock 案例跑通 scan→export 全链，校验不崩 + 契约全覆盖；改完脚本先跑它。