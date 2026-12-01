"""条款级评测：逐类 precision / recall，再按业务权重加权。

口径（与只报整体 F1 的做法不同）：
  * 逐类统计，防止“管辖法律”这类大类样本掩盖“违约金上限”这类关键条款的漏检。
  * 预测区间与某个标注区间重叠比例（相对较短者）≥ overlap 即命中。
  * 漏检（FN）与误报（FP）分别统计。
  * 标注数少于 min_support 的类别单独报告，不计入加权平均。
"""
from __future__ import annotations

from dataclasses import dataclass, field

Span = tuple[int, int]


def overlaps(a: Span, b: Span, min_ratio: float = 0.5) -> bool:
    inter = min(a[1], b[1]) - max(a[0], b[0])
    if inter <= 0:
        return False
    shorter = min(a[1] - a[0], b[1] - b[0])
    return shorter > 0 and inter / shorter >= min_ratio


@dataclass
class CategoryScore:
    category: str
    tp: int = 0       # 命中的标注数
    fn: int = 0       # 漏检的标注数
    fp: int = 0       # 没有对应标注的预测数
    pred_tp: int = 0  # 命中标注的预测数

    @property
    def support(self) -> int:
        return self.tp + self.fn

    @property
    def precision(self) -> float:
        n = self.pred_tp + self.fp
        return self.pred_tp / n if n else 0.0

    @property
    def recall(self) -> float:
        return self.tp / self.support if self.support else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def score(pred: dict[str, dict[str, list[Span]]], gold: dict[str, dict[str, list[Span]]],
          overlap: float = 0.5) -> dict[str, CategoryScore]:
    """pred / gold: doc_id -> category -> spans。只评 gold 中出现的文档。"""
    scores: dict[str, CategoryScore] = {}
    for doc_id, per_cat in gold.items():
        cats = set(per_cat) | set(pred.get(doc_id, {}))
        for cat in cats:
            s = scores.setdefault(cat, CategoryScore(cat))
            g_spans = per_cat.get(cat, [])
            p_spans = pred.get(doc_id, {}).get(cat, [])
            for g in g_spans:
                if any(overlaps(p, g, overlap) for p in p_spans):
                    s.tp += 1
                else:
                    s.fn += 1
            for p in p_spans:
                if any(overlaps(p, g, overlap) for g in g_spans):
                    s.pred_tp += 1
                else:
                    s.fp += 1
    return scores


@dataclass
class Report:
    weighted_f1: float
    weighted_recall: float
    weighted_precision: float
    per_category: dict[str, dict] = field(default_factory=dict)
    excluded_small: list[str] = field(default_factory=list)


def report(scores: dict[str, CategoryScore], weights: dict[str, float] | None = None,
           min_support: int = 5) -> Report:
    """weights: 类别 → 业务权重（缺省为 1）。support < min_support 的类别只报告、不入均值。"""
    weights = weights or {}
    counted = {c: s for c, s in scores.items() if s.support >= min_support}
    total_w = sum(weights.get(c, 1.0) for c in counted) or 1.0

    def wavg(attr: str) -> float:
        return round(sum(weights.get(c, 1.0) * getattr(s, attr) for c, s in counted.items()) / total_w, 4)

    return Report(
        weighted_f1=wavg("f1"), weighted_recall=wavg("recall"), weighted_precision=wavg("precision"),
        per_category={c: {"support": s.support, "precision": round(s.precision, 4), "recall": round(s.recall, 4),
                          "f1": round(s.f1, 4), "missed": s.fn, "false_positive": s.fp,
                          "counted": c in counted}
                      for c, s in sorted(scores.items())},
        excluded_small=sorted(c for c in scores if c not in counted),
    )
