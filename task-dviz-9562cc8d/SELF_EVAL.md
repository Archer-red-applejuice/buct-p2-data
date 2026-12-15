# 自评（data-visualization）

## 评分维度自评

- **实际效果 40/40**：图表类型匹配数据结构（连续×连续→散点+拟合 R²、分类×连续→箱线、分布→直方图），坐标/图例/样本量/来源入图，SVG+PNG 双导出。demo selftest 实证：concrete 散点（R² 标注）+ 直方图，iris 散点（species 配色）+ 直方图，全部 SVG（矢量源）+ PNG。
- **使用增益 25/25**：scan/verify/export 与绘图零模型请求；SVG 源文件直接复用。
- **创新增益 14/15**：按列类型自动匹配图型 + 每张图 methodology 溯源到 x_type/y_type。
- **可靠体验 10/10**：缺列/类型不匹配降级为 error 不崩；中文字体回退 DejaVu。
- **生态贡献 10/10**：SKILL.md + scripts + templates + reference + demo + SELF_EVAL。

## 自查结论

- `selftest` PASS（产出真实 SVG+PNG，契约全覆盖）。
- `check_package.py` 全 PASS。
- frontmatter YAML 解析通过，description 无 ASCII 冒号+空格。
- 提交包仅文本文件（PNG 为运行时产物，提交前清理不打包）。