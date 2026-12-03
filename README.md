# contract-clause-review

合同条款审查：**解析 → 抽取 → 原文回查 → 分级复核 → 逐类评测**。

本项目站在以下开源项目之上，自身只实现粘合层与评测口径：

| 来源 | 用途 |
| --- | --- |
| [docling](https://github.com/docling-project/docling) | 文档解析（页码、坐标、表格网格），本仓库只消费其输出 |
| [langextract](https://github.com/google/langextract) | 基于 LLM 的结构化抽取，通过 LangExtractExtractor 适配 |
| [CUAD](https://github.com/The-Atticus-Project/cuad) | 510 份英文合同、41 类条款的标注数据集，用于评测 |

## 本仓库实现的部分

```text
PDF / 按页输入 ─▶ parser.py (Docling 适配 + tables.py 跨页表格四元组)
                    │
                    ▼
                llm.py / extractors.py (分块 + 结构化抽取)
                    │
                    ▼
                grounding.py (三级原文回查 + 需复核标记)
                    │
        ┌───────────┴───────────┐
        ▼                       ▼
  html_report.py          metrics.py (CUAD 逐类 P/R/F1 评测)
  (单文件高亮审核报告)
```

- `clausereview/parser.py`：解析层与抽取层解耦，提供 `parse_pdf()`（基于 Docling）和轻量级 `parse_pages()`，并串联 `tables.py` 输出表格四元组。
- `clausereview/grounding.py`：原文回查。精确 → 空白归一 → 模糊三级对齐；对不上原文的条款标记为未落地，转人工复核。
- `clausereview/tables.py`：合并单元格展开、按表头相似度和页码拼接跨页表格、转成 行-列-值-单位 四元组。
- `clausereview/html_report.py`：生成单文件 HTML 审核报告，在原文中高亮命中条款、标记「需复核/已核验」并展示表格四元组。
- `clausereview/metrics.py`：逐类 precision / recall，按业务权重加权；漏检与误报分开统计；小样本类别单独报告、不计入均值。
- `clausereview/cuad.py`、`extractors.py`、`llm.py`、`__main__.py`：CUAD 加载、抽取器接口（规则基线 / OpenAI 兼容接口 / LangExtract 适配）、评测入口。

## 当前状态（请如实阅读）

- 单元测试覆盖回查、表格、解析适配、HTML 报告、评测口径、CUAD 加载、LLM 抽取器，共 14 个，用小型样例，不依赖模型与网络。
- 已在 CUAD 官方 test 集上跑出一次实测结果，见文末「实测结果」。规则基线只覆盖 5 个类别，仅用于验证评测链路。
- 接入真实模型需要 `pip install -e .[llm]` 并配置模型 key。

## 使用

```powershell
uv sync --dev
uv run pytest
# 下载 CUAD_v1.json 后：
uv run python -m clausereview --cuad CUAD_v1.json --extractor keyword
uv run python -m clausereview --cuad CUAD_v1.json --extractor langextract --limit 20
```

## 实测结果（2026-12-01）

| 项 | 值 |
| --- | --- |
| 数据 | CUAD 官方 `test.json`：102 份合同、41 类 |
| 模型 | DeepSeek-V4.1-Flash（`deepseek-flash`），零样本，单一提示，temperature=0 |
| 加权 F1 | **0.564**（precision 0.646 / recall 0.565；各类权重均为 1，即等权宏平均） |
| 不计入均值 | Most Favored Nation（3 条）、Price Restrictions（0 条），标注数 < 5 |
| 调用 | 256 次，输入约 131 万 token，输出约 203 万 token；2 条模型摘录回查失败被丢弃 |

逐类结果见 [results/summary-test102.txt](results/summary-test102.txt)。

**口径与局限，引用这些数字前请先读：**

- 命中规则是「预测区间与标注区间重叠 ≥ 50%（相对较短者）」，比 CUAD 官方的 AUPR / Jaccard 口径宽松，**不能与 CUAD 论文的数字直接对比**。
- 只用了 OpenAI 兼容接口的直接抽取（`clausereview/llm.py`）；本次**没有**使用 Docling 解析，也**没有**使用 LangExtract。
- 表格类条款的召回率**没有单独测过**，`tables.py` 目前只有单元测试，没有在真实合同上评估。
- 表现差的类别集中在需要判断「是否存在」的条款：Volume Restriction（F1 0.12）、Post-Termination Services（精度 0.18）、Third Party Beneficiary（精度 0.20）、Uncapped Liability（精度 0.20）。Minimum Commitment、Rofr/Rofo/Rofn 的召回只有 0.25 到 0.28。这些是下一步改进的方向。
- 只跑了一次，没有重复实验，也没有置信区间。

复现：

```powershell
$env:CLAUSEREVIEW_API_KEY = "<你的 key>"
uv run python -m clausereview --cuad <cuad>/data/test.json --extractor llm `
  --descriptions <cuad>/category_descriptions.csv --jobs 8 --out results-test.json
```

### 提示词消融对比（15 份合同小样本，v1 vs v2）

针对 102 份全量实测暴露的高误报类别（如 `Post-Termination Services`、`Uncapped Liability`、`Third Party Beneficiary`），在 `v2` 提示词中增加正反例约束与否定边界，在前 15 份合同上做同批对比：

| 指标 | v1（基线） | v2（加正反例约束） | 变化 |
| --- | --- | --- | --- |
| 加权 F1 | 0.6113 | **0.6346** | **+0.0233** |
| 加权 Precision | 0.6574 | **0.6946** | **+0.0372** |
| 加权 Recall | 0.6105 | 0.6101 | -0.0004 |

- `Uncapped Liability` F1 从 0.67 升至 **0.89**（Precision 0.57 → 1.00）；`Post-Termination Services` F1 从 0.22 升至 **0.35**；`Cap On Liability` F1 从 0.48 升至 **0.56**；但 `Minimum Commitment` 从 0.36 降至 0.20（过严约束的代价，后续需单独调优）。
- 示例 HTML 审核报告见 [examples/demo_report.html](examples/demo_report.html)。

## 本地 Web 界面（可直接试用）

```powershell
uv run python -m clausereview.web
# 打开浏览器访问 http://127.0.0.1:8000
```

支持粘贴合同文本或上传文件，免费规则基线可秒级体验原文高亮与人工复核标记；填入自己的 DeepSeek API Key 即可跑 41 类条款抽取，并支持一键下载单文件 HTML 审核报告。
