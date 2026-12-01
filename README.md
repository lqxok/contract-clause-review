# contract-clause-review

合同条款审查：**解析 → 抽取 → 原文回查 → 分级复核 → 逐类评测**。

本项目站在以下开源项目之上，自身只实现粘合层与评测口径：

| 来源 | 用途 |
| --- | --- |
| [docling](https://github.com/docling-project/docling) | 文档解析（页码、坐标、表格网格），本仓库只消费其输出 |
| [langextract](https://github.com/google/langextract) | 基于 LLM 的结构化抽取，通过 LangExtractExtractor 适配 |
| [CUAD](https://github.com/The-Atticus-Project/cuad) | 510 份英文合同、41 类条款的标注数据集，用于评测 |

## 本仓库实现的部分

- `clausereview/grounding.py`：原文回查。精确 → 空白归一 → 模糊三级对齐；对不上原文的条款标记为未落地，转人工复核。
- `clausereview/tables.py`：合并单元格展开、按表头相似度和页码拼接跨页表格、转成 行-列-值-单位 四元组。
- `clausereview/metrics.py`：逐类 precision / recall，按业务权重加权；漏检与误报分开统计；小样本类别单独报告、不计入均值。
- `clausereview/cuad.py`、`extractors.py`、`__main__.py`：CUAD 加载、抽取器接口（规则基线 + LangExtract 适配）、评测入口。

## 当前状态（请如实阅读）

- 单元测试覆盖回查、表格、评测口径、CUAD 加载，共 7 个，用小型样例，不依赖模型与网络。
- **尚未在完整 CUAD 上跑出模型成绩。** 仓库内没有任何 F1 数字；规则基线只覆盖 5 个类别，仅用于验证评测链路。
- 接入真实模型需要 `pip install -e .[llm]` 并配置模型 key。

## 使用

```powershell
uv sync --dev
uv run pytest
# 下载 CUAD_v1.json 后：
uv run python -m clausereview --cuad CUAD_v1.json --extractor keyword
uv run python -m clausereview --cuad CUAD_v1.json --extractor langextract --limit 20
```