# statistical-analysis — 统计分析 Skill

对固定真实数据（UCI Concrete/Iris/Wine 或汇总表）做描述统计、组间比较与相关性，每项检验写全「方法 + 样本量 + 统计量 + p 值 + 效应量」。

## 使用

```bash
python3 "$SKILL_DIR/scripts/dstat.py" scan    --case /input/case.json --input /input --work /app/work
python3 "$SKILL_DIR/scripts/dstat.py" verify  --input /app/work/analysis.json --work /app/work
python3 "$SKILL_DIR/scripts/dstat.py" export  --input /app/work/analysis.json --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/dstat.py" selftest
```

## 方法

1. `scan` 探查类型/缺失/重复/异常，原始表落 `work/tables/*.csv`。
2. Agent 定策略（处置口径、比较/相关变量）写 `work/analysis.json`。
3. `export` 确定性执行：去重 + 哨兵值→缺失 + 异常处置（默认保留）+ 描述统计（含 95% CI）+ 组间比较（自动 Shapiro/Levene → t/Welch/Mann-Whitney 或 ANOVA/Kruskal + 成对比较与多重校正）+ 相关（pearson/spearman/kendall + pearson CI）；产出 `statistical_report.md` + `result.json`。

## 限制

- 样本量 <3 不输出 p/效应量（写「样本不足」）。
- 效应量口径与检验对应：Cohen's d / η²（参数）、Cliff's delta / ε²（非参数）。
- 不编造结论；材料不支持时字段补「未报告」。

## 失败处理

数据读取失败/样本不足时，`result.json` 仍结构完整、`status=partial`，契约字段 setdefault 补全 + gaps。

## 自查

- `selftest`：用 demo 三表（concrete/iris/wine，含重复/缺失/异常）跑通全链，断言契约覆盖；已通过。
- `check_package.py submission`：全 PASS。
- frontmatter yaml 校验：通过。