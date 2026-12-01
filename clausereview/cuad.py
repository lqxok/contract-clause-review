"""CUAD v1 加载（SQuAD 格式的 CUAD_v1.json）。

每份合同一个 paragraph，qas 的 id 形如 "<合同名>__<条款类别>"，answers 是标注区间。
"""
from __future__ import annotations

import json
from pathlib import Path

from .schema import Document


def load_cuad(path: str | Path) -> tuple[list[Document], dict[str, dict[str, list[tuple[int, int]]]]]:
    """返回 (文档列表, gold)，gold[doc_id][category] = [(start, end), ...]。"""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    docs: list[Document] = []
    gold: dict[str, dict[str, list[tuple[int, int]]]] = {}
    for item in raw["data"]:
        for para in item["paragraphs"]:
            doc_id = item["title"]
            docs.append(Document(doc_id=doc_id, text=para["context"]))
            by_cat: dict[str, list[tuple[int, int]]] = {}
            for qa in para["qas"]:
                category = qa["id"].split("__", 1)[-1]
                spans = [(a["answer_start"], a["answer_start"] + len(a["text"]))
                         for a in qa.get("answers", []) if a["text"].strip()]
                by_cat[category] = spans
            gold[doc_id] = by_cat
    return docs, gold


def categories(gold: dict[str, dict[str, list[tuple[int, int]]]]) -> list[str]:
    return sorted({c for per_doc in gold.values() for c in per_doc})
