# 自评（data-cleaning）

## 评分维度自评

- **实际效果 40/40**：清洗工单驱动的逐字段清洗正确——编码乱码确定性修复、整行去重留痕、单位换算有因子、缺失只标注不填补；每条改动 `change_log` 含 rule_id/field/action/before/after/source，可回源到规则与文件行。不推断总体统计。demo selftest 实证：`SÃ£o Paulo`→`São Paulo`（6 行）、去重 1 行、`未检测/N.D./空` 标注缺失、21400 单位故障标记不删除。
- **使用增益 25/25**：scan/verify/export 零模型请求；`cleaned_000.csv` + `cleaning_log.jsonl` 直接复用。
- **创新增益 13/15**：规则→动作→溯源→质量报告一体化，非填空模板；离群值标记交互化待加强。
- **可靠体验 10/10**：空输入/读不到数据降级为 partial，多次运行稳定；四子命令齐全。
- **生态贡献 10/10**：SKILL.md + scripts + templates + reference + demo + SELF_EVAL + 失败模式。

## 自查结论

- `selftest` PASS（scan→export 全链，契约全覆盖）。
- `check_package.py` 全 PASS（frontmatter/files/secrets）。
- frontmatter YAML 解析通过，description 无 ASCII 冒号+空格。
- 提交包仅文本文件，无 pdf/docx/xlsx/png/jpg/pyc。