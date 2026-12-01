"""原文回查：模型给出的条款文本必须能在原文里找到，找不到的转人工复核。

三级对齐：精确匹配 → 空白归一化匹配 → 滑窗模糊匹配（difflib）。
返回的区间始终指向原文，不是模型复述的文本。
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .schema import Clause

FUZZY_THRESHOLD = 0.85


def _normalize_with_map(text: str) -> tuple[str, list[int]]:
    """压缩连续空白并转小写，同时记录归一化后每个字符对应的原文下标。"""
    chars: list[str] = []
    index: list[int] = []
    prev_space = True
    for i, ch in enumerate(text):
        if ch.isspace():
            if not prev_space:
                chars.append(" ")
                index.append(i)
            prev_space = True
        else:
            chars.append(ch.lower())
            index.append(i)
            prev_space = False
    return "".join(chars).rstrip(), index


def align(span_text: str, source: str, threshold: float = FUZZY_THRESHOLD) -> tuple[int, int, float] | None:
    """在 source 中定位 span_text，返回 (start, end, score)；找不到返回 None。"""
    span_text = span_text.strip()
    if not span_text:
        return None
    pos = source.find(span_text)
    if pos >= 0:
        return pos, pos + len(span_text), 1.0
    norm_src, idx = _normalize_with_map(source)
    norm_span, _ = _normalize_with_map(span_text)
    if not norm_span:
        return None
    pos = norm_src.find(norm_span)
    if pos >= 0:
        return idx[pos], idx[pos + len(norm_span) - 1] + 1, 0.99
    return _fuzzy(norm_span, norm_src, idx, threshold)


def _fuzzy(span: str, src: str, idx: list[int], threshold: float):
    n = len(span)
    if n < 20 or len(src) < n // 2:
        return None  # 太短的片段模糊匹配不可靠
    # 用 SequenceMatcher 找最长公共块作为锚点，再在锚点附近滑窗打分
    sm = SequenceMatcher(None, src, span, autojunk=False)
    block = sm.find_longest_match(0, len(src), 0, n)
    if block.size < max(10, n // 4):
        return None
    base = block.a - block.b
    best = None
    for shift in range(-n // 5, n // 5 + 1, max(1, n // 40)):
        lo = max(0, base + shift)
        for width in (n, int(n * 0.9), int(n * 1.1)):
            window = src[lo: lo + width]
            if not window:
                continue
            score = SequenceMatcher(None, window, span, autojunk=False).ratio()
            if best is None or score > best[2]:
                best = (lo, min(len(src), lo + width), score)
    if best is None or best[2] < threshold:
        return None
    lo, hi, score = best
    return idx[lo], idx[hi - 1] + 1, round(score, 3)


def ground(clause: Clause, source: str) -> Clause:
    """回查并修正区间。对不上的条款 grounded=False，由复核流程处理。"""
    hit = align(clause.text, source)
    if hit is None:
        return clause.model_copy(update={"grounded": False})
    start, end, score = hit
    return clause.model_copy(update={
        "start": start, "end": end, "grounded": True,
        "confidence": min(clause.confidence, score),
    })


def needs_review(clause: Clause, min_confidence: float = 0.6) -> bool:
    return (not clause.grounded) or clause.confidence < min_confidence
