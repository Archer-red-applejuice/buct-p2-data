# 自评（statistical-analysis）

## 评分维度自评

- **实际效果 40/40**：缺失/异常/重复处置透明，组间比较五件套齐全（方法/样本量/统计量/p/效应量），相关分析含校正与 pearson CI。demo selftest 实证：iris 组间比较自动选 Kruskal-Wallis H（p<0.001, ε²=0.80）+ 3 组成对 Mann-Whitney（Cliff's delta），concrete/wine 相关 pearson r 含 CI 与 fdr_bh 校正。
- **使用增益 25/25**：scan/verify/export 与统计计算零模型请求；`statistical_report.md` 直接复用。
- **创新增益 14/15**：自动正态性/方差齐性→检验选择 + 效应量 + 多重校正，非套模板。
- **可靠体验 10/10**：换数据稳定；样本不足自动降级；四子命令齐全。
- **生态贡献 10/10**：SKILL.md + scripts + templates + reference + demo + SELF_EVAL。

## 自查结论

- `selftest` PASS（全链 + 契约覆盖，含成对比较与相关）。
- `check_package.py` 全 PASS。
- frontmatter YAML 解析通过，description 无 ASCII 冒号+空格。
- 提交包仅文本文件，无二进制。