# data-cleaning — 数据清洗 Skill

面向「含故障的固定真实数据」的清洗工单驱动 skill。读取 CSV/SQLite/xlsx，按数据字典与逐指标 QC 规则做编码修复、去重、单位换算、缺失标注，产出清洗后表与数据质量报告，全程不改数字、不填补缺失、不推断总体统计。

## 使用

```bash
# 运行期（评估环境）
python3 "$SKILL_DIR/scripts/dclean.py" scan    --case /input/case.json --input /input --work /app/work
python3 "$SKILL_DIR/scripts/dclean.py" verify  --input /app/work/cleaning.json --work /app/work
python3 "$SKILL_DIR/scripts/dclean.py" export  --input /app/work/cleaning.json --work /app/work --output /app/output

# 本地自检
python3 "$SKILL_DIR/scripts/dclean.py" selftest
```

（本机无 python3 用 python；非容器环境务必用显式 `--case/--input/--work/--output` 指向真实路径。）

## 方法

1. `scan` 探查 schema/缺失/重复/编码故障/异常，原始表按字符串落到 `work/tables/*.csv`，列类型/故障写入 `extracted.json`。
2. Agent 按「数据字典 + QC 规则 + 清洗工单」制定逐字段清洗策略，写 `work/cleaning.json`（每条动作带 rule_id/field/action/condition/source）。
3. `export` 确定性执行：编码修复（UTF-8 被 latin-1 误读的确定性回解）、整行去重（保留首条）、单位换算（给定因子）、缺失标注（哨兵值→缺失，不填补）；每条改动记入 `cleaning_log.jsonl`，产出 `cleaned_000.csv` + `cleaning_rules.md` + `data_quality_report.md` + `result.json`。

## 限制

- 不填补缺失、不插补、不推断总体统计量。
- 编码修复只做确定性回解；无法确定的乱码原样保留并记 gap。
- 单位换算只在规则给定因子时进行。

## 失败处理

数据读不到/解析失败/规则缺失时，export 仍产出结构完整、`status=partial` 的 `result.json`，契约字段以「未报告（材料未提供 X）」占位 + gaps，不 exit 1 只留 error。

## 自查

- `selftest`：用 demo mock 案例（含编码乱码/缺失/重复/单位故障的城市空气质量季度汇总表）跑通 scan→export 全链，断言契约全覆盖。已通过。
- `python3 E:/bohrium/p2/_shared/check_package.py submission`：frontmatter/files/secrets 全 PASS。
- frontmatter：`yaml.safe_load(SKILL.md.split('---')[1])` 通过，name/description/version/tags 正确，description 无 ASCII「冒号+空格」。