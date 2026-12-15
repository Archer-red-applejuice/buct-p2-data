# 统计分析 result 结构与字段口径

`/app/output/result.json` 顶层字段（对应 `case.json` 的 `output_contract`）。

## 契约字段（必须覆盖）

| 字段 | 类型 | 口径 |
|-|-|-|
| `summary_statistics` | object | 每表一份：数值列描述（n/missing/mean/median/std/min/max/q1/q3/iqr/skewness/kurtosis/ci95_mean）与分类列频数、样本量 n_rows |
| `statistical_tests` | object | `group_comparisons`（组间比较）+ `notes`（缺失/异常/重复处置说明）。每组比较含 comparison/test/n₁/n₂(或 n_groups)/统计量(t/F/U/H)/p_value/p_adjusted/correction/effect_size/measure |
| `correlation_analysis` | list | 每对：pair/n/method/pearson|spearman|kendall/r/p_value/ci95(pearson)/p_adjusted/correction |
| `conclusions` | string | 差异方向、显著性、效应量、相关强弱、限制，与数字一致 |

## 通用字段

| 字段 | 口径 |
|-|-|
| `case_id` | 从 `/input/case.json` 复制 |
| `status` | `ok`/`partial`/`blocked` |
| `summary` | 数据范围、处置、主结果、边界 |
| `sources` | 数据来源 `{type,name,file,path}` |
| `uncertainty` | 不确定点 |
| `gaps` | 未覆盖字段/材料缺失 |
| `artifacts` | 产物（statistical_report.md） |

## 检验方法选择口径（脚本自动）

1. 两样本：先 Shapiro 正态性检验，再 Levene 方差齐性。
   - 均正态且方差齐 → 独立样本 t 检验（等方差），效应量 Cohen's d。
   - 均正态但方差不齐 → Welch t 检验，效应量 Cohen's d。
   - 任一组非正态 → Mann-Whitney U，效应量 Cliff's delta。
2. ≥3 组：均正态且方差齐 → one-way ANOVA，效应量 η²；否则 Kruskal-Wallis H，效应量 ε²；成对比较（bonferroni/holm/fdr_bh 校正）。
3. 相关：pearson（连续、线性）+ 95% CI（Fisher z 变换，n>3 且 |r|<1）；spearman/kendall 为秩相关备选。
4. 效应量基准：Cohen's d 0.2/0.5/0.8 小/中/大；η² 0.01/0.06/0.14 小/中/大。

## 处置口径

- 缺失：不按 0 统计，`notes` 写明各列缺失数。
- 重复：整行去重保留首条，`notes` 写行数变化。
- 异常：IQR 极值默认保留，`notes` 写明检出数；winsorize/remove 需显式记录。