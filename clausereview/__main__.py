"""python -m clausereview --cuad CUAD.json [--extractor keyword|llm|langextract] [--limit N] [--jobs 4]"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .cuad import categories, load_cuad
from .extractors import KeywordBaseline, LangExtractExtractor, to_spans
from .metrics import report, score


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clausereview")
    ap.add_argument("--cuad", required=True, help="CUAD 的 json（官方 test.json 或 CUADv1.json）")
    ap.add_argument("--extractor", choices=["keyword", "llm", "langextract"], default="keyword")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--weights", default="", help="JSON 文件：类别 → 业务权重")
    ap.add_argument("--min-support", type=int, default=5)
    ap.add_argument("--descriptions", default="", help="CUAD 的 category_descriptions.csv（llm 抽取器用）")
    ap.add_argument("--model", default="deepseek-flash")
    ap.add_argument("--base-url", default="https://api.deepseek.com")
    ap.add_argument("--prompt-version", choices=["v1", "v2"], default="v1", help="llm 抽取器提示词版本")
    ap.add_argument("--html-dir", default="", help="可选：为每份合同生成单文件 HTML 审核报告到该目录")
    ap.add_argument("--out", default="", help="把预测与评测报告写到这个 json")
    args = ap.parse_args(argv)

    docs, gold = load_cuad(args.cuad)
    docs = docs[: args.limit or None]
    gold = {d.doc_id: gold[d.doc_id] for d in docs}
    cats = categories(gold)
    stats = None
    if args.extractor == "keyword":
        ex = KeywordBaseline()
    elif args.extractor == "llm":
        from .llm import OpenAICompatExtractor, load_descriptions
        desc = load_descriptions(args.descriptions) if args.descriptions else {}
        ex = OpenAICompatExtractor(
            model=args.model, base_url=args.base_url, descriptions=desc, prompt_version=args.prompt_version
        )
        stats = ex.stats
    else:
        ex = LangExtractExtractor()
    with ThreadPoolExecutor(max_workers=max(args.jobs, 1)) as pool:
        extracted = list(pool.map(lambda d: ex.extract(d, cats), docs))
    if args.html_dir:
        from .html_report import render_html
        out_dir = Path(args.html_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for d, clauses in zip(docs, extracted):
            safe_name = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in d.doc_id)
            (out_dir / f"{safe_name}.html").write_text(render_html(d, clauses), encoding="utf-8")
    pred = {d.doc_id: to_spans(clauses) for d, clauses in zip(docs, extracted)}
    weights = json.load(open(args.weights, encoding="utf-8")) if args.weights else None
    rep = report(score(pred, gold), weights, args.min_support)
    payload = {"extractor": args.extractor, "model": args.model if args.extractor == "llm" else None,
               "prompt_version": args.prompt_version if args.extractor == "llm" else None,
               "docs": len(docs), "llm_stats": stats, **rep.__dict__}
    if args.out:
        Path(args.out).write_text(json.dumps({**payload, "pred": pred}, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
