# multi-step-analysis-agent — 多步分析编排 Skill

导入 → 核对字段 → 清洗 → 统计 → 出图 → 写报告六段流水线，每步留痕（`step_log`），输出整合报告 Markdown + 图件，可复盘可重放。

## 使用

```bash
python3 "$SKILL_DIR/scripts/dpipe.py" scan    --case /input/case.json --input /input --work /app/work
python3 "$SKILL_DIR/scripts/dpipe.py" verify  --input /app/work/analysis.json --work /app/work
python3 "$SKILL_DIR/scripts/dpipe.py" export  --input /app/work/analysis.json --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/dpipe.py" selftest
```

## 方法

`scan` 探查类型/缺失/异常/重复 → Agent 定策略写 `analysis.json` → `export` 确定性执行六步并在 `step_log` 记录 `{step,status,detail}`：import（逐表读入）/ verify_fields（列核对）/ clean（去重+标注+异常）/ statistics（描述+组间比较+相关，五件套）/ figure（scatter/box，SVG+PNG）/ report（`final_report.md`）。统计口径与 data-statistics 一致。

## 限制

- 不跳步；任一步失败显式降级。
- 样本不足/缺列/图失败均在 step_log 留痕且不编造。

## 失败处理

数据读取失败时 `result.json` 结构完整、`status=partial`，契约字段补「未报告」+ gaps，step_log 记 error。

## 自查

- `selftest`：用 demo 三表跑通六步全链，断言契约覆盖；已通过。
- `check_package.py submission`：全 PASS（PNG 清理）。
- frontmatter yaml 校验：通过。