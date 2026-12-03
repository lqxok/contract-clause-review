"""抽取器接口。

  * KeywordBaseline：关键词 + 句子切分的规则基线，无需模型，用来验证评测链路、给模型方案当下限。
  * LangExtractExtractor：google/langextract 适配器（需安装 langextract 并配置模型 key），
    抽取结果经 grounding 回查后才算数。
"""
from __future__ import annotations

import re
from typing import Protocol

from .grounding import ground
from .schema import Clause, Document

# 少量类别关键词，仅作基线示例，不追求覆盖 CUAD 全部 41 类
KEYWORDS: dict[str, list[str]] = {
    "Governing Law": ["governed by", "governing law", "laws of the", "适用法律", "法律管辖", "本协议适用"],
    "Termination For Convenience": ["terminate this agreement for convenience", "terminate for convenience",
                                    "terminate this agreement at any time", "随时解除", "无因解除", "提前书面通知解除"],
    "Cap On Liability": ["in no event shall", "aggregate liability", "liability shall not exceed",
                         "赔偿责任上限", "累计赔偿", "不超过"],
    "Non-Compete": ["shall not compete", "non-compete", "not engage in any business",
                    "不得竞争", "竞业限制", "不得从事"],
    "Audit Rights": ["right to audit", "audit rights", "inspect the books",
                     "审计权", "查阅账簿", "核查财务记录"],
}

_SENT = re.compile(r"(?<=[.;])\s+(?=[A-Z0-9(])|(?<=[。；])\s*")


class Extractor(Protocol):
    def extract(self, doc: Document, categories: list[str]) -> list[Clause]: ...


class KeywordBaseline:
    def __init__(self, keywords: dict[str, list[str]] | None = None):
        self.keywords = keywords or KEYWORDS

    def extract(self, doc: Document, categories: list[str]) -> list[Clause]:
        out: list[Clause] = []
        pos = 0
        for sent in _SENT.split(doc.text):
            start = doc.text.find(sent, pos)
            if start < 0:
                continue
            pos = start + len(sent)
            low = sent.lower()
            for cat in categories:
                if any(k in low for k in self.keywords.get(cat, [])):
                    out.append(Clause(category=cat, text=sent, start=start, end=start + len(sent),
                                      confidence=0.5, grounded=True))
        return out


class LangExtractExtractor:
    """调用 langextract；需要 `pip install langextract` 和模型 key（如 LANGEXTRACT_API_KEY）。"""

    def __init__(self, model_id: str = "gemini-2.5-flash", prompt: str | None = None, examples=None):
        self.model_id = model_id
        self.prompt = prompt or ("Extract contract clauses of the requested categories. "
                                 "Use exact text from the contract; do not paraphrase.")
        self.examples = examples or []

    def extract(self, doc: Document, categories: list[str]) -> list[Clause]:
        import langextract as lx  # 延迟导入：没装也不影响评测与测试

        result = lx.extract(
            text_or_documents=doc.text,
            prompt_description=self.prompt + " Categories: " + ", ".join(categories),
            examples=self.examples, model_id=self.model_id,
        )
        clauses = []
        for e in result.extractions:
            if e.extraction_class not in categories:
                continue
            clauses.append(ground(Clause(category=e.extraction_class, text=e.extraction_text, start=0, end=0), doc.text))
        return clauses


def to_spans(clauses: list[Clause], require_grounded: bool = True) -> dict[str, list[tuple[int, int]]]:
    spans: dict[str, list[tuple[int, int]]] = {}
    for c in clauses:
        if require_grounded and not c.grounded:
            continue
        spans.setdefault(c.category, []).append((c.start, c.end))
    return spans
