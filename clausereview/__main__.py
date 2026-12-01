"""python -m clausereview --cuad CUAD_v1.json [--extractor keyword|langextract] [--limit N]"""
from __future__ import annotations

import argparse
import json

from .cuad import categories, load_cuad
from .extractors import KeywordBaseline, LangExtractExtractor, to_spans
from .metrics import report, score


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clausereview")
    ap.add_argument("--cuad", required=True, help="CUAD_v1.json 路径")
    ap.add_argument("--extractor", choices=["keyword", "langextract"], default="keyword")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--weights", default="", help="JSON 文件：类别 → 业务权重")
    ap.add_argument("--min-support", type=int, default=5)
    args = ap.parse_args(argv)

    docs, gold = load_cuad(args.cuad)
    docs = docs[: args.limit or None]
    gold = {d.doc_id: gold[d.doc_id] for d in docs}
    cats = categories(gold)
    ex = KeywordBaseline() if args.extractor == "keyword" else LangExtractExtractor()
    pred = {d.doc_id: to_spans(ex.extract(d, cats)) for d in docs}
    weights = json.load(open(args.weights, encoding="utf-8")) if args.weights else None
    rep = report(score(pred, gold), weights, args.min_support)
    print(json.dumps(rep.__dict__, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
